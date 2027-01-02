"""One item, priced off every source it has.

The order is the whole of it: an unidentified item against its own kind, a
waystone by its tier or by what it sells for, whatever trades in bulk by its
book, gear by a search, then the index, and last a reason why nothing priced
it. Each step answers with a PricedItem or hands on with None.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

from sox import report
from sox.ggg.exchange import ExchangeClosed
from sox.ggg.session import SearchDown
from sox.valuation import candidates
from sox.valuation.categories import category_for
from sox.valuation.classify import ItemClass, classify, display_name
from sox.valuation.exchange_pricer import price_by_exchange
from sox.valuation.index_pricer import index_key, index_price_for
from sox.valuation.query import explain_query, explain_selection
from sox.valuation.rolls import (
    roll_percentiles,
    roll_percentiles_from_item,
    roll_score,
    roll_score_from_item,
)
from sox.valuation.trade_pricer import SEARCH_CAP, price_by_search
from sox.valuation.unidentified import RUNGS, is_unidentified
from sox.valuation.waystones import (
    loot_score,
    sale_searches,
    sale_texts,
    waystone_stat_texts,
    waystone_tier,
)
from sox.valuation.worth import estimate


def price_item(item, index, rates, mod_index, base_rules, unique_rules,
               notables, trade, cache, cfg, exchange=None,
               fills=None) -> report.PricedItem:
    """One item priced off every source it has, whichever are up.

    The exchange bucket locks out exactly as the search one does — its 429
    hands out a minute — and live that refusal escaped the item entirely:
    "ERROR   SearchDown: locked out for 61s" for an omen the index priced
    fine. A refused book is set aside like a refused search: the item is
    priced off what is left, and the report says the exchange was down. The
    books are still asked, since a cached one answers under any lockout —
    the cache is read before the session is.
    """
    refused, closed = 0.0, ""

    def book(name: str):
        nonlocal refused, closed
        try:
            return price_by_exchange(name, exchange, rates.get("divine"), fills=fills)
        except SearchDown as exc:
            refused = exc.seconds
        except ExchangeClosed as exc:
            closed = str(exc)
        return None

    entry = index_price_for(item, index)
    job = _Job(
        item=item, entry=entry, rates=rates, mod_index=mod_index,
        base_rules=base_rules, notables=notables, trade=trade, cache=cache, cfg=cfg,
        exchange=exchange, book=book,
        verdict=candidates.assess(item, entry, mod_index, base_rules, unique_rules),
        # A lockout longer than a minute: nothing is queued behind it. Every
        # item is priced with what is left — the index, the book, the loot
        # score — and the report says the search was down.
        down=float(getattr(trade, "down", lambda: 0.0)()) if trade is not None else 0.0,
    )
    priced = (_unidentified(job) or _waystone_by_tier(job) or _listed_in_bulk(job)
              or _searched(job) or _bulk(job) or _indexed(job) or _unpriced(job))
    if closed and priced.tag == "unpriced:no-book":
        priced = replace(priced, tag="unpriced:book-closed")    # unread is not empty
    return replace(priced, exchange_down=refused, exchange_closed=closed)


@dataclass
class _Job:
    """The item, the sources, and what the steps before have found out."""

    item: dict
    entry: Any
    rates: dict[str, float]
    mod_index: Any
    base_rules: Any
    notables: Any
    trade: Any
    cache: Any
    cfg: Any
    exchange: Any
    book: Callable[[str], Any]      # the exchange read, None when it is refused
    verdict: candidates.Verdict
    down: float                     # seconds of search lockout, set when one starts

    @cached_property
    def category(self) -> str | None:
        return category_for(self.item)

    @cached_property
    def is_waystone(self) -> bool:
        return self.category == "map.waystone"

    @cached_property
    def sixteen(self) -> bool:
        """A sixteen is searched whatever it scores: its bulk book is one AFK
        account's wall at 1 ex under a 99-ex search floor."""
        return waystone_tier(self.item) == 16

    @cached_property
    def worth(self):
        """A rare's mods, priced one by one."""
        return estimate(self.item, divine_ex=self.rates.get("divine"))

    @cached_property
    def identity(self) -> dict:
        """The game's own label and the trade category we search it under.

        More use than the internal pricing path: the category is what a search
        actually queries, and a wrong one silently returns the wrong market.
        """
        return {"item_class_name": self.item.get("itemClass") or "",
                "category": self.category}

    @cached_property
    def scored(self) -> dict:
        """What the hand-set score says, and the buyer it says it for."""
        group, count, bonus = candidates.coherence_of(self.item, self.mod_index)
        return {
            "score": self.verdict.score,
            "breakdown": tuple(candidates.score_rows(
                self.item, self.mod_index, self.base_rules)),
            "coherence_group": group, "coherence_count": count, "coherence_bonus": bonus,
        }

    def ask(self, category: str, *args, **kw):
        return price_by_search(self.item, category, *args, self.trade, self.cache,
                               self.rates, status=self.cfg.status, **kw)

    def answer(self, price_ex: float | None, source: str, tag: str | None,
               **fields) -> report.PricedItem:
        return report.PricedItem(
            name=display_name(self.item), item_class=classify(self.item),
            price_ex=price_ex, source=source, tag=tag, reason=self.verdict.reason,
            **fields)

    def off_book(self, bulk, tag: str | None, **fields) -> report.PricedItem:
        return self.answer(
            bulk.price_ex, "exchange", tag, offers=bulk.offers, stock=bulk.stock,
            ask_ex=bulk.ask_ex, bid_ex=bulk.bid_ex, quoted=bulk.quoted,
            traded_ex=bulk.traded_ex, **fields)

    def off_search(self, found, price_ex: float | None, source: str, tag: str | None,
                   **fields) -> report.PricedItem:
        return self.answer(price_ex, source, tag, **{
            "listings": found.listings, "matches": found.matches,
            "median_ex": found.median_ex, "p25_ex": found.p25_ex,
            "confidence": found.confidence, "skewed": found.skewed,
            "searches_used": found.searches_used, "from_cache": found.from_cache,
            **self.identity, **fields})


def _unidentified(job: _Job) -> report.PricedItem | None:
    """Priced against the other unidentified copies of its base; None when the
    trade site has no category to ask under."""
    if (not is_unidentified(job.item) or job.trade is None or job.down
            or job.category is None):
        return None
    try:
        found = job.ask(job.category, {}, {}, max_searches=job.cfg.max_searches,
                        true_low=job.is_waystone)
    except SearchDown as exc:
        job.down = exc.seconds
        return None
    priced = found.ceiling_ex is not None
    # A waystone nobody lists unidentified still has its tier's book, except
    # a sixteen, whose book is bait.
    if not priced and job.is_waystone and not job.sixteen:
        return None
    # Nothing found, so the report states the widest question that was asked.
    rung = found.relax_used if priced else len(RUNGS) - 1
    return job.off_search(
        found, found.ceiling_ex, "trade" if priced else "unpriced",
        found.tag if priced else "unpriced:not-traded-unidentified",
        relax_used=found.relax_used, rungs=found.rungs,
        query_stats=tuple(explain_query(job.item, {}, {}, relax=rung)))


def _waystone_by_tier(job: _Job) -> report.PricedItem | None:
    """A stone nobody would search for: its tier's bulk book.

    A waystone is searched to SELL: when it is worth running (RUN_LOOT up),
    so the report can say which pays more, and when one total sits at its
    market cliff, where the stone looks good, is not, and still sells. Any
    other is the tier's commodity: its search caps at 100,000 matches and the
    bulk book holds thousands.
    """
    if not job.is_waystone or not (
            job.down or not (sale_searches(job.item) or job.sixteen)):
        return None
    bulk = None
    if job.exchange is not None and job.item.get("baseType") and not job.sixteen:
        bulk = job.book(job.item["baseType"])
    said = {"loot": loot_score(job.item), "search_down": job.down, **job.identity}
    if bulk is None:
        return job.answer(None, "unpriced", "unpriced:no-book", **said)
    return job.off_book(bulk, "waystone", **said)


def _listed_in_bulk(job: _Job) -> report.PricedItem | None:
    """An item the exchange lists by name is a commodity, and the bulk book
    is its market: a plain Breachstone searched clean matched zero trade
    listings and was reported "above market — may be the good one",
    advice written for gear. The ids are one cached call (a week's TTL),
    so the name test costs nothing. Waystones stay out: the step above
    already chose the book, and a sale-cliff stone or a sixteen is
    searched to sell on purpose. A rolled magic or rare never matches —
    its baseType is the affixed line, and the exchange names plain units.
    """
    if (job.exchange is None or job.is_waystone
            or index_key(job.item) not in job.exchange.ids()):
        return None
    bulk = job.book(index_key(job.item))
    return None if bulk is None else job.off_book(bulk, None, **job.identity)


def _searched(job: _Job) -> report.PricedItem | None:
    """Gear, and a waystone to sell: what copies at least as good ask."""
    item = job.item
    force = getattr(job.cfg, "force", False)
    if (job.trade is None or job.down or not job.category
            or not wants_search(job.verdict, job.entry, item, force=force)):
        return None
    result, only, spent = None, None, 0
    try:
        # A waystone's totals, best question first; one question for the rest.
        for question in sale_searches(item) or (None,):
            result = job.ask(job.category, job.mod_index, job.notables,
                             max_searches=job.cfg.max_searches, only=question,
                             base_only=job.worth is None)
            only, spent = question, spent + result.searches_used
            if result.ceiling_ex is not None:
                break
    except SearchDown as exc:
        # Locked out mid-ladder: this item and the next ones are
        # priced without the search until it lapses.
        job.down = exc.seconds
    if result is None:
        return None
    if job.is_waystone and result.ceiling_ex is None and item.get("baseType"):
        floor = _waystone_floor(job, only, spent)
        if floor is not None:
            return floor
    # Past the cap the engine sorts only a kept sample — measured
    # live, tier 15+ alone floored at 3 ex while its own subsets
    # floored at 1 ex and at 1 transmute — so the low is noise. A
    # search that caps has described a commodity, and a commodity's
    # market is its bulk book: Waystone (Tier 15) held 6,957 online
    # units against the sample's ten. Gear never has a book, so this
    # reroutes nothing else.
    # A sixteen keeps the sample: its book is bait.
    if (result.matches >= SEARCH_CAP and job.exchange is not None
            and item.get("baseType") and not job.sixteen):
        bulk = job.book(item["baseType"])
        if bulk is not None:
            return job.off_book(bulk, "capped-search", loot=loot_score(item),
                                **job.identity)
    # Explain the rung that actually produced the price, not rung 0.
    relax = result.relax_used
    group, stats = explain_selection(item, job.mod_index, job.notables, relax=relax)
    return job.off_search(
        result, result.ceiling_ex,
        "trade" if result.ceiling_ex is not None else "unpriced", result.tag,
        rune_inflated=result.rune_inflated, **job.scored,
        relax_used=relax, rungs=result.rungs, searches_used=spent,
        searched_group=group, searched_stats=stats,
        sale=sale_texts(item),          # the totals that sell a stone not worth running
        query_stats=tuple(explain_query(item, job.mod_index, job.notables, relax=relax)),
        unsearched=tuple(candidates.unsearched_rows(
            item, job.mod_index, job.notables, relax=relax)),
        map_stats=tuple(waystone_stat_texts(item, job.category, only=only)),
        loot=loot_score(item), worth=job.worth, search_down=job.down)


def _waystone_floor(job: _Job, only, spent: int) -> report.PricedItem | None:
    """The least a stone is worth when nothing at least as good is listed.

    It is above what is listed — worth knowing — but it is still at least its
    tier. For a fifteen the book by tier is that floor; for a sixteen the book
    is bait, and the floor is one more search on the tier alone.
    """
    item = job.item
    said = {"loot": loot_score(item), "sale": sale_texts(item)}
    if job.sixteen:
        try:
            floor = job.ask(job.category, job.mod_index, job.notables,
                            max_searches=1, only=(), true_low=True)
        except SearchDown as exc:
            # What the first search said still stands.
            job.down = exc.seconds
            return None
        if floor.ceiling_ex is None:
            return None
        return job.off_search(
            floor, floor.ceiling_ex, "trade", "waystone-floor",
            searches_used=spent + floor.searches_used,
            map_stats=tuple(waystone_stat_texts(item, job.category, only=())), **said)
    bulk = job.book(item["baseType"]) if job.exchange is not None else None
    if bulk is None:
        return None
    return job.off_book(
        bulk, "waystone-floor", search_down=job.down,
        map_stats=tuple(waystone_stat_texts(item, job.category, only=only)),
        **said, **job.identity)


def _bulk(job: _Job) -> report.PricedItem | None:
    """The exchange answers before the index: the game's own fills when the
    item traded enough, the online books behind them. It carries only what
    trades in bulk — currency, runes, essences, omens, fragments, gems,
    waystones — and returns nothing for gear, so the index still prices
    everything else. Currency never reaches the trade search, so this is the
    only cross-check the index gets: chaos sat indexed at 17.6 ex against a
    book that says 32.5.
    """
    bulk = job.book(index_key(job.item)) if job.exchange is not None else None
    return None if bulk is None else job.off_book(bulk, None)


def _indexed(job: _Job) -> report.PricedItem | None:
    if job.entry is None:
        return None
    # Free to compute from the item's own advanced descriptions, and it is
    # what tells you whether the index's single number describes YOUR copy.
    roll_pct = roll_score_from_item(job.item)
    if roll_pct is None:
        roll_pct = roll_score(candidates.item_mods(job.item), job.entry.metadata)
    return job.answer(job.entry.price_ex, "index", None, quantity=job.entry.quantity,
                      roll_pct=roll_pct, best_roll_pct=best_roll(job.item, job.entry))


def _unpriced(job: _Job) -> report.PricedItem:
    return job.answer(None, "unpriced", _why_unpriced(job), search_down=job.down,
                      worth=job.worth, **job.scored, **job.identity)


def _why_unpriced(job: _Job) -> str:
    item_class = classify(job.item)
    if item_class is ItemClass.UNKNOWN:
        return "unpriced:unknown-class"
    if job.category is None:
        # Said plainly, because it is fixable and nothing else here is. The
        # item is priceable, the search simply has no category to ask under —
        # and "no-index" read as a fact about the market rather than a gap in
        # a table in this repo.
        return f"unpriced:no-category:{job.item.get('itemClass') or item_class}"
    if job.worth is not None:
        # Never junk, however low the score: a rare the score passed over asks
        # about as much as one it liked at the same mods price (1,886 of them,
        # 2026-12-26), and "JUNK" under "about 67 ex" said two things at once.
        return "unpriced:search-down" if job.down else "mods-only"
    if is_unidentified(job.item):
        # No mod is known, so the score is nought and "junk" would be a verdict
        # on an item nobody has seen.
        return "unpriced:search-down" if job.down else "unpriced:unidentified"
    if not job.verdict.should_search:
        # Scored too low to be worth one of a limited number of searches.
        # Called junk rather than unpriced: "unpriced" reads as a failure,
        # when the tool in fact reached a confident verdict about the item.
        return "junk"
    # A lockout: not queued behind it, priced with what is left, and the
    # report says the search was down rather than that nothing matched.
    return "unpriced:search-down" if job.down else "unpriced:no-index"


def wants_search(verdict, entry, item, force: bool = False) -> bool:
    """Whether to spend a search on this item.

    Coherence decides WHICH stats to search on, and is reported so you can
    judge the answer — but it no longer decides WHETHER to search. Anything
    the index cannot price gets searched, so copying an item always produces
    a number rather than a verdict about the item's quality.
    """
    if force or verdict.should_search:
        return True
    return entry is None and category_for(item) is not None


def best_roll(item, entry) -> float | None:
    """The item's strongest roll, preferring its own advanced descriptions.

    Those carry the range on the same line as the value, so nothing can
    misalign; the index template has to be matched by text.
    """
    percentiles = roll_percentiles_from_item(item)
    if not percentiles and entry is not None:
        percentiles = roll_percentiles(candidates.item_mods(item), entry.metadata)
    return max(percentiles) if percentiles else None
