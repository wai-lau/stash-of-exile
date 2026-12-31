"""A handful of listings is not a market.

A quarterstaff worth about 3ex once reported 320ex: three listings matched,
and the cheapest of those three was a far better item priced at a divine.
Pricing must keep widening until the sample means something.
"""

from pathlib import Path

from sox import itemtext
from sox.cache import Cache
from sox.ggg.trade import Listing
from sox.price_text import fmt_price
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import RELAX_STEPS, build_query, query_hash
from sox.valuation.trade_pricer import MIN_SAMPLE, price_by_search

MODS = build_index(load_mods())
NOTABLES = load_notables()
FIXTURES = Path(__file__).parent / "fixtures" / "items"
RATES = {"exalted": 1.0, "divine": 320.0}

ITEM = itemtext.parse(
    (Path(__file__).parent / "fixtures" / "items" / "RareItem.txt").read_text()
)


class ScriptedTrade:
    """Returns a scripted (count, prices) per successive relaxation rung."""

    def __init__(self, rungs):
        self.rungs = rungs
        self.searches = 0

    def search(self, query):
        count, _ = self.rungs[min(self.searches, len(self.rungs) - 1)]
        self.searches += 1
        return f"q{self.searches}", [f"h{i}" for i in range(count)], count

    def fetch(self, query_id, hashes):
        _, prices = self.rungs[min(self.searches - 1, len(self.rungs) - 1)]
        return [Listing(amount=p, currency="exalted", account="a") for p in prices]


def price(trade, tmp_path, item=None, cache=None):
    item = ITEM if item is None else item
    return price_by_search(
        item, category_for(item), MODS, NOTABLES, trade,
        cache or Cache(tmp_path / "c.sqlite"), RATES,
    )


def test_keeps_relaxing_when_the_sample_is_too_small(tmp_path):
    """Three listings must not settle the price when widening finds a market."""
    trade = ScriptedTrade([
        (3, [320.0, 400.0, 500.0]),          # the outlier-only rung
        (12, [1.0, 2.0, 3.0, 4.0, 40.0]),    # the real market
    ])
    result = price(trade, tmp_path)
    assert trade.searches >= 2, "must not stop at a 3-listing sample"
    assert result.ceiling_ex == 1.0
    assert result.confidence == "firm"


def test_accepts_a_thin_sample_only_after_exhausting_the_ladder(tmp_path):
    """Scarce items still get an answer — labelled, not silently confident."""
    trade = ScriptedTrade([(3, [320.0, 400.0, 500.0])])
    result = price(trade, tmp_path)
    assert result.ceiling_ex == 320.0
    assert result.confidence == "thin"
    assert trade.searches > 1, "should have tried to widen first"


def test_median_is_reported_alongside_the_low(tmp_path):
    """The cheapest listing alone hides a skewed distribution."""
    trade = ScriptedTrade([(12, [1.0, 2.0, 3.0, 100.0, 200.0])])
    result = price(trade, tmp_path)
    assert result.ceiling_ex == 1.0
    assert result.median_ex == 3.0


def test_firm_requires_a_real_sample():
    assert MIN_SAMPLE >= 8


def test_a_dump_listing_is_marked(tmp_path):
    """One person dumping at 0.2ex does not make the item worth 0.2ex: a low
    far under the body of the market is a dump, and the report says so."""
    trade = ScriptedTrade([(12, [0.2, 30.0, 36.0, 40.0, 45.0])])
    result = price(trade, tmp_path)
    assert result.ceiling_ex == 0.2, "the low is still reported"
    assert result.skewed is True


def test_a_tight_market_has_no_dump(tmp_path):
    trade = ScriptedTrade([(12, [10.0, 11.0, 12.0, 13.0])])
    assert price(trade, tmp_path).skewed is False


def test_a_price_cached_by_an_older_version_still_replays(tmp_path):
    """The row on disk can carry a field this version no longer has."""
    cache = Cache(tmp_path / "c.sqlite")
    query = build_query(ITEM, category_for(ITEM), MODS, NOTABLES, status="any")
    first = price(ScriptedTrade([(12, [10.0, 11.0])]), tmp_path, cache=cache)
    cache.put("trade_price", query_hash(query),
              {**first.__dict__, "suggested_ask_ex": 9.0}, ttl=3600)
    replay = ScriptedTrade([(12, [99.0])])
    assert price(replay, tmp_path, cache=cache).ceiling_ex == 10.0
    assert replay.searches == 0


def test_a_rare_with_priced_mods_is_never_priced_as_a_bare_base(tmp_path):
    """The last rung keeps no mods, and what it finds is a base."""
    trade = ScriptedTrade([(0, [])])
    price(trade, tmp_path)
    walked = trade.searches
    trade = ScriptedTrade([(0, [])])
    result = price_by_search(ITEM, category_for(ITEM), MODS, NOTABLES, trade,
                             Cache(tmp_path / "d.sqlite"), RATES, base_only=False)
    assert trade.searches == walked - 1
    assert result.ceiling_ex is None
    assert min(asked for asked, _, _ in result.rungs) >= 1


def test_result_records_which_rung_priced_it(tmp_path):
    """The explanation must describe the search that actually ran.

    On an item whose trimming rungs are each a different query — ITEM's are
    the same one four times over, so they are searched once between them.
    The chest's first two are one search too: the site's limit leaves room for
    three of its four mods.
    """
    chest = itemtext.parse((FIXTURES / "SpiritLifeChest.txt").read_text())
    trade = ScriptedTrade([
        (0, []),
        (0, []),
        (12, [5.0, 6.0, 7.0]),
    ])
    result = price(trade, tmp_path, item=chest)
    assert result.relax_used == 4
    assert result.tag == "relaxed:4"


def test_a_rung_that_repeats_the_query_is_not_searched_again(tmp_path):
    """Widening only widens when it changes the query.

    An item with one searchable mod keeps that mod at every rung above the
    bare one — the whole item, then caps of 4, 3, 2, 1 — so five of its six
    rungs are the same search, and they were all issued. That is what
    "searching…" looked like on a loop.
    """
    from sox.valuation.query import query_hash

    rungs = [query_hash(build_query(ITEM, category_for(ITEM), MODS, NOTABLES,
                                    relax=step))
             for step in range(len(RELAX_STEPS))]
    assert len(set(rungs)) == 2, "five rungs, one query, and then the bare one"

    trade = ScriptedTrade([(0, [])])
    price(trade, tmp_path)
    assert trade.searches == 2, "one search per distinct rung, not per rung"


def test_a_replay_of_the_whole_ladder_costs_nothing(tmp_path):
    """Only the winning rung used to be stored, so a second copy of the same
    item re-ran every rung before it — live, and then reported the replay as
    having cost no searches at all."""
    cache = Cache(tmp_path / "c.sqlite")
    chest = itemtext.parse((FIXTURES / "SpiritLifeChest.txt").read_text())
    script = [(0, []), (0, []), (12, [5.0, 6.0, 7.0])]

    first = price(ScriptedTrade(script), tmp_path, item=chest, cache=cache)
    assert first.searches_used == 3 and first.from_cache is False

    again = ScriptedTrade(script)
    second = price(again, tmp_path, item=chest, cache=cache)
    assert again.searches == 0, "every rung was already on disk"
    assert second.searches_used == 0 and second.from_cache is True
    assert (second.ceiling_ex, second.relax_used) == (first.ceiling_ex,
                                                      first.relax_used)


def test_a_cached_price_does_not_claim_a_search(tmp_path):
    """Replaying a stored result costs no API call.

    Reporting the count from when it was first computed makes a free lookup
    look like a fresh one, which hides how much of a session was cached.
    """
    cache = Cache(tmp_path / "c.sqlite")
    first = ScriptedTrade([(12, [5.0, 6.0, 7.0])])
    price_by_search(ITEM, category_for(ITEM), MODS, NOTABLES, first, cache, RATES)
    assert first.searches == 1

    second = ScriptedTrade([(12, [5.0, 6.0, 7.0])])
    result = price_by_search(ITEM, category_for(ITEM), MODS, NOTABLES, second,
                             cache, RATES)
    assert second.searches == 0, "must not hit the API again"
    assert result.from_cache is True
    assert result.searches_used == 0


def test_the_reported_count_is_what_matched_not_what_we_fetched(tmp_path):
    """"10 listings" appeared on every item with a real market.

    One fetch call is enough to find the cheap end, so we only ever price the
    cheapest 10 — but reporting that count as the market size made a thin
    result and a thousand-listing result look identical.
    """
    from sox.report import PricedItem, render

    class WideMarket:
        searches = 0

        def search(self, query):
            return "q1", [f"h{i}" for i in range(10)], 842

        def fetch(self, query_id, hashes):
            return [Listing(amount=p, currency="exalted", account="a")
                    for p in range(1, 11)]

    result = price_by_search(
        ITEM, category_for(ITEM), MODS, NOTABLES, WideMarket(),
        Cache(tmp_path / "c.sqlite"), RATES,
    )
    assert result.listings == 10, "we priced the cheapest 10"
    assert result.matches == 842, "but 842 items matched"

    text = render(ITEM, PricedItem(
        name="X", item_class="Helmets", price_ex=1.0, source="trade",
        tag="exact", listings=result.listings, matches=result.matches,
    ), RATES)
    assert "cheapest 10 of 842 listings" in text


def test_a_price_under_half_a_cent_is_still_a_price(tmp_path):
    """One augmentation rounded to 0.0, which was reported as no price."""
    result = price(ScriptedTrade([(9, [0.001] * 9)]), tmp_path)
    assert (result.ceiling_ex, result.p25_ex, result.median_ex) == (0.001, 0.001, 0.001)
    assert fmt_price(result.ceiling_ex, RATES) == "<0.01 ex"
