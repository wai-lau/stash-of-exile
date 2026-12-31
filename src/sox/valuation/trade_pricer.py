"""Search, fetch, and turn listings into a price.

Zero results is information, not an error: nothing at least as good as our
item is currently listed. Those are the items most worth looking at by hand,
so they are flagged rather than dropped.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

from sox.cache import TTL, Cache
from sox.ggg.session import SearchDown, TooComplex
from sox.valuation.allowlists import ModEntry
from sox.valuation.defences import meets_without_runes
from sox.valuation.query import RELAX_STEPS, build_query, query_hash
from sox.valuation.unidentified import is_unidentified

FETCH_LIMIT = 10   # the fetch endpoint takes at most 10 hashes per call
FETCH_CEILING = 30  # at most three calls when rune-inflated listings thin it

# The most matches a search reports: 100,000 on 2026-12-30, 10,000 before. At it
# the site cuts the list BEFORE it sorts it, so the "cheapest" are the cheapest
# of a sample: every Tier 16 waystone read "from 73 ex" while 7,700 of them
# asked 40 or less. Under it, at 10,840, 61,413 and 77,014 matches, the low was
# the true one.
SEARCH_CAP = 100_000
UNDER_CAP_TRIES = 3

# A handful of listings is not a market. With three results the cheapest can
# easily be a mispriced outlier or a far better item, which is how a
# quarterstaff worth ~3ex once reported 320ex. Keep relaxing until the sample
# is big enough to mean something, and label the confidence when it is not.
MIN_SAMPLE = 8
THIN_SAMPLE = 3


@dataclass(frozen=True)
class TradeResult:
    ceiling_ex: float | None      # cheapest comparable listing
    median_ex: float | None       # middle of the sample; outlier-resistant
    tag: str
    listings: int                 # how many we priced: the cheapest FETCH_LIMIT
    searches_used: int
    matches: int = 0              # how many the search actually found
    rune_inflated: int = 0        # dropped: only cleared the floor via runes
    confidence: str = "firm"      # firm | thin | very-thin
    relax_used: int = 0           # which ladder rung produced this
    p25_ex: float | None = None   # lower quartile
    skewed: bool = False          # low is far below the body of the market
    from_cache: bool = False      # replayed, so it cost nothing this time
    stats: int = 0                # how many stat filters this rung asked for
    prices: tuple[float, ...] = ()   # the cheapest listings fetched, in exalted
    # The rungs walked before this one — (stats asked, matches, prices) —
    # each too thin to price on, and each an answer about THIS item that
    # the price below does not give. Live, a belt's rung 2 found one
    # listing at 35 divine and the report priced it off 3,087 at 1 ex
    # without a word about the one.
    rungs: tuple[tuple[int, int, tuple[float, ...]], ...] = ()


_FIELDS = {field.name for field in fields(TradeResult)}


def _confidence(count: int) -> str:
    if count >= MIN_SAMPLE:
        return "firm"
    return "thin" if count >= THIN_SAMPLE else "very-thin"


def _cents(value: float) -> float:
    """Two decimals, but never nought: one augmentation is a price, and at 0.0
    it was reported as no price at all."""
    return round(value, 2) or value


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(int(len(ordered) * fraction), len(ordered) - 1)
    return ordered[index]


# A low this far under the median is a dump listing, not the market price.
SKEW_RATIO = 10.0


def _under_the_cap(query: dict, prices: list[float], trade,
                   rates: dict[str, float]) -> tuple[list[float], int, int]:
    """`(prices, matches, searches)`: the search asked again for nothing
    dearer than the low it just gave, until the whole answer fits the cap or
    the low stops falling. A short answer is filled up with the dearer
    sample it came from."""
    matches, searches = SEARCH_CAP, 0
    while matches >= SEARCH_CAP and searches < UNDER_CAP_TRIES:
        low = min(prices)
        body = query["query"]
        try:
            query_id, hashes, found = trade.search({**query, "query": {
                **body, "filters": {**body["filters"], "trade_filters": {
                    "filters": {"price": {"max": low}}}}}})
        except (SearchDown, TooComplex):
            break
        searches += 1
        listings = trade.fetch(query_id, hashes[:FETCH_LIMIT]) if hashes else []
        cheaper = [p for p in (l.to_exalted(rates) for l in listings) if p is not None]
        if not cheaper:
            break
        matches = found
        dearer = [p for p in prices if p > max(cheaper)]
        prices = (sorted(cheaper) + sorted(dearer))[:FETCH_LIMIT]
        if min(cheaper) >= low:
            break
    return prices, matches, searches


def price_by_search(
    item: dict,
    category: str,
    index: dict[str, ModEntry],
    notables: dict[str, tuple[str, ...]],
    trade,
    cache: Cache,
    rates: dict[str, float],
    status: str = "any",
    min_results: int = 1,
    max_searches: int = 6,
    only: tuple[str, ...] | None = None,
    base_only: bool = True,
    true_low: bool = False,
) -> TradeResult:
    """`base_only` allows the last rung, which keeps no mods at all. On a rare
    whose mods have a price of their own it answers far worse than they do:
    over the 28 rares it priced, the ask was typically 64 times off on weapons
    and over a thousand on armour, against 4 and 6 for the mods.

    `true_low` is for a price reported as a floor: past the cap it asks again
    for the real cheapest, which costs up to three more searches."""
    searches = 0
    best: TradeResult | None = None
    best_at: int | None = None     # best's index in walked, when it is thin
    walked: list[tuple[int, int, tuple[float, ...]]] = []
    seen: set[str] = set()
    refused: TooComplex | None = None
    # An unidentified item's next rung gives up its tier, which is most of its
    # price: a few of the same tier say more than a hundred of any.
    enough = ("firm", "thin") if is_unidentified(item) else ("firm",)

    # The budget is spent on SEARCHES, not on rungs. A rung answered from the
    # cache, or one that repeats the rung above it, costs no API call and must
    # not eat a rung the ladder still needs — counting iterations instead
    # stopped a replay short of the answer already on disk.
    for step in range(len(RELAX_STEPS)):
        if searches >= max_searches:
            break
        if step and not RELAX_STEPS[step] and not base_only:
            break
        query = build_query(item, category, index, notables, status=status,
                            relax=step, only=only)
        key = query_hash(query)

        # The first rung asks for the whole item, so on an item with fewer
        # stats than the second rung's cap the two rungs are the same search.
        # Re-running it cannot answer differently — widen instead.
        if key in seen:
            continue
        seen.add(key)

        # EVERY rung is cached, not only the winning one. Storing the winner
        # alone meant a second copy of the same item re-ran every rung before
        # it, live: a spear that had relaxed to the last rung paid four
        # searches to arrive back at the answer already on disk, and then
        # reported the whole replay as costing nothing.
        asked = sum(len(group["filters"]) for group in query["query"]["stats"])
        cached = cache.get("trade_price", key)
        if cached is not None:
            if cached.get("empty"):
                # Searched before and it answered nothing. Widen, as the first
                # walk did — re-asking cannot produce a different rung.
                walked.append((asked, 0, ()))
                continue
            # An older version's row can carry a field this one dropped.
            kept = {k: v for k, v in cached.items() if k in _FIELDS}
            result = TradeResult(**{**kept, "from_cache": True,
                                    "prices": tuple(cached.get("prices", ())),
                                    "rungs": ()})
            if result.confidence in enough:
                best, best_at = result, None
                break
            if best is None:
                best, best_at = result, len(walked)
            walked.append((result.stats or asked, result.matches, result.prices))
            continue

        searches += 1
        try:
            query_id, hashes, matches = trade.search(query)
        except TooComplex as exc:
            # build_query keeps to the limit as measured. Should the site lower
            # it again, the next rung asks for less.
            refused = exc
            continue
        if matches < min_results:
            cache.put("trade_price", key, {"empty": True}, ttl=TTL["trade_price"])
            walked.append((asked, matches, ()))
            continue

        # A listing can clear our defence floor purely on its socketed runes,
        # and it is then not a comparable — it is a worse item wearing our
        # defences. The buyer supplies their own runes, so those come off
        # before the listing counts. Live, all four cheapest matches for a
        # 1294-Evasion Forgotten Warden were rune-inflated: 1376 showing,
        # 1260 without.
        required = (query["query"]["filters"]
                    .get("equipment_filters", {}).get("filters", {}))
        listings, inflated = [], 0
        # Dropping them thins the sample, so read deeper rather than pricing
        # off whatever the first page happened to leave.
        for start in range(0, min(len(hashes), FETCH_CEILING), FETCH_LIMIT):
            batch = trade.fetch(query_id, hashes[start : start + FETCH_LIMIT])
            for listing in batch:
                if required and not meets_without_runes(listing.item, required):
                    inflated += 1
                    continue
                listings.append(listing)
            if len(listings) >= FETCH_LIMIT or not batch:
                break

        prices = [p for p in (l.to_exalted(rates) for l in listings) if p is not None]
        if not prices:
            cache.put("trade_price", key, {"empty": True}, ttl=TTL["trade_price"])
            walked.append((asked, matches, ()))
            continue

        # Judged on the first count: thousands are listed, however few of them
        # share the lowest price.
        confidence = _confidence(matches)
        if true_low and matches >= SEARCH_CAP:
            prices, matches, more = _under_the_cap(query, prices, trade, rates)
            searches += more

        cheapest = min(prices)
        middle = _median(prices)
        quartile = _percentile(prices, 0.25)
        skewed = middle > 0 and cheapest * SKEW_RATIO < middle

        result = TradeResult(
            ceiling_ex=_cents(cheapest),
            median_ex=_cents(middle),
            p25_ex=_cents(quartile),
            tag="exact" if step == 0 else f"relaxed:{step}",
            listings=len(prices),
            matches=matches,
            rune_inflated=inflated,
            searches_used=searches,
            confidence=confidence,
            relax_used=step,
            skewed=skewed,
            stats=asked,
            prices=tuple(prices[:FETCH_LIMIT]),
        )
        # A floor still read off a cut sample is not kept: the next copy asks.
        if not (true_low and matches >= SEARCH_CAP):
            cache.put("trade_price", key, result.__dict__, ttl=TTL["trade_price"])
        # Keep the first usable answer, but keep relaxing while the sample is
        # too small to trust — a wider search finds the ordinary listings that
        # actually set the price.
        if result.confidence in enough:
            best, best_at = result, None
            break
        if best is None:
            best, best_at = result, len(walked)
        walked.append((asked, matches, result.prices))

    if best is None and refused is not None and not walked:
        raise refused       # no answer is not "nothing as good is listed"
    if best is None:
        return TradeResult(None, None, "unpriced:above-market", 0, searches,
                           rungs=tuple(walked))

    # What this run actually spent, which on a full replay is nothing — and
    # the rungs above the answer, the thin one that IS the answer aside.
    rungs = tuple(entry for i, entry in enumerate(walked) if i != best_at)
    return TradeResult(**{**best.__dict__, "searches_used": searches, "rungs": rungs})
