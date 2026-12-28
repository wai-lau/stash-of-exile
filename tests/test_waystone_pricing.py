"""A waystone from its tooltip to its price: search, bulk book, or neither."""

from pathlib import Path

import pytest

from sox import itemtext
from sox.valuation.allowlists import load_bases, load_mods, load_notables, load_uniques
from sox.valuation.mods import build_index

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()
BASES = load_bases()
UNIQUES = load_uniques()


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def test_a_waystone_is_priced_off_its_tiers_bulk_book_without_a_search(tmp_path):
    """A plain waystone is never searched. Its search caps at 10,000 matches —
    a commodity, and the exchange carries that commodity by tier: Waystone
    (Tier 15) held 6,957 online units — so the search only ever spent a
    call to learn what the book already said. What separates one stone from
    another is the loot score, computed from the tooltip."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.exchange import Book, Offer
    from sox.valuation.waystones import loot_score

    class NoSearch:
        def search(self, query):
            raise AssertionError("a waystone must not be searched")

        fetch = search

    class BulkBook:
        def ids(self):
            return {"Waystone (Tier 14)": "waystone-14"}

        def book(self, item_id, have="exalted"):
            if item_id == "waystone-14" and have == "exalted":
                return Book([Offer(ratio=24.0, stock=500)], 2501)
            return Book([], 0)

    item = load("RareMap")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES,
        NoSearch(), Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=BulkBook(),
    )
    assert priced.source == "exchange"
    assert priced.tag == "waystone"
    assert priced.price_ex == 24.0
    assert priced.loot == loot_score(item) == (31, "reroll")
    assert priced.map_stats == (), "nothing was searched"
    assert priced.category == "map.waystone"


def test_a_waystone_without_a_book_is_unpriced_but_still_scored(tmp_path):
    """The wiring end to end: a waystone priced by search hands the report
    the stats the price rested on."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    class OneRung:
        def search(self, query):
            return "q1", [f"h{i}" for i in range(12)], 12

        def fetch(self, query_id, hashes):
            return [Listing(amount=2.0, currency="exalted", account="a")
                    for _ in hashes]

    item = load("RareMap")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, OneRung(),
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    # No exchange to hand (--no-trade): still no search, still the score.
    assert priced.source == "unpriced"
    assert priced.tag == "unpriced:no-book"
    assert priced.loot == (31, "reroll")
    assert priced.map_stats == ()


def test_a_waystone_worth_juicing_is_searched_on_its_totals(tmp_path):
    """From 80 up a stone is worth a search: the
    comparable is one at least as good on all five totals, which the bulk
    book by tier cannot say — and a sixteen is searched whatever it scores,
    its book being bait."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing
    from sox.valuation.waystones import loot_score

    class OneRung:
        def __init__(self):
            self.queries = []

        def search(self, query):
            self.queries.append(query)
            return "q1", [f"h{i}" for i in range(12)], 12

        def fetch(self, query_id, hashes):
            return [Listing(amount=2.0, currency="exalted", account="a")
                    for _ in hashes]

    item = load("RareMapFakeAllProps")
    assert loot_score(item) == (86, "juice it")
    trade = OneRung()
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, trade,
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    assert priced.source == "trade"
    sent = trade.queries[0]["query"]["filters"]["map_filters"]["filters"]
    assert sent["map_rare_monsters"] == {"min": 32}
    assert "monster rarity 32%+" in priced.map_stats
    assert priced.loot == (86, "juice it")


def test_a_stone_worth_running_is_searched_for_its_sale_price(tmp_path):
    """Asked for on every loot total it has, at its own numbers, and the
    report says whether that price beats running it."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing
    from sox.valuation.waystones import loot_score

    class OneRung:
        def __init__(self):
            self.queries = []

        def search(self, query):
            self.queries.append(query)
            return "q1", [f"h{i}" for i in range(12)], 148

        def fetch(self, query_id, hashes):
            return [Listing(amount=260.0, currency="exalted", account="a")
                    for _ in hashes]

    item = load("SellableMap")
    assert loot_score(item) == (83, "juice it")
    trade = OneRung()
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, trade,
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    assert priced.source == "trade"
    assert priced.price_ex == 260.0
    assert priced.sale == ()
    assert len(trade.queries) == 1
    assert trade.queries[0]["query"]["filters"]["map_filters"]["filters"] == {
        "map_tier": {"min": 15}, "map_iir": {"min": 84}, "map_packsize": {"min": 5},
        "map_rare_monsters": {"min": 15}, "map_magic_monsters": {"min": 10}}


def test_a_stone_better_than_all_listed_is_searched_again_on_what_sells_it(tmp_path):
    """Nothing as good as monster rarity 70, pack size 20, item rarity 20 and
    effectiveness 20 is listed, so the monster rarity alone answers, and the
    searched row says that is all the price rests on."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing
    from sox.valuation.waystones import loot_score

    class SecondAnswers:
        def __init__(self):
            self.asked = []

        def search(self, query):
            self.asked.append(set(query["query"]["filters"]["map_filters"]["filters"]))
            hits = 0 if len(self.asked) == 1 else 12
            return "q", [f"h{i}" for i in range(hits)], hits

        def fetch(self, query_id, hashes):
            return [Listing(amount=570.0, currency="exalted", account="a") for _ in hashes]

    item = load("JuicyMap")
    assert loot_score(item) == (107, "chase")
    trade = SecondAnswers()
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, trade,
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    assert [len(asked) for asked in trade.asked] == [5, 2]
    assert priced.source == "trade" and priced.price_ex == 570.0
    assert priced.map_stats == ("tier 15+", "monster rarity 70%+")
    assert priced.searches_used == 2
    assert priced.loot == (107, "chase")


def test_a_sixteen_with_nothing_as_good_listed_falls_to_its_tier_not_the_book(tmp_path):
    """The sixteen's bulk book is one AFK account's 63 stones at 1 ex under
    a 99-ex search floor. A sixteen is searched whatever it scores, and when
    nothing at least as good is listed the tier alone is the floor."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    class TierOnlyAnswers:
        def __init__(self):
            self.queries = []

        def search(self, query):
            self.queries.append(query)
            filters = query["query"]["filters"]["map_filters"]["filters"]
            if set(filters) == {"map_tier"}:
                return "q2", [f"h{i}" for i in range(10)], 10000
            return "q1", [], 0

        def fetch(self, query_id, hashes):
            return [Listing(amount=99.0, currency="exalted", account="a")
                    for _ in hashes]

    class BaitBook:
        def ids(self):
            return {"Waystone (Tier 16)": "waystone-16"}

        def book(self, item_id, have="exalted"):
            raise AssertionError("a sixteen is never priced off the book")

    item = load("RareMapFakeAllProps")
    trade = TierOnlyAnswers()
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, trade,
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=BaitBook(),
    )
    assert priced.source == "trade"
    assert priced.tag == "waystone-floor"
    assert priced.price_ex == 99.0
    sent = trade.queries[-1]["query"]["filters"]["map_filters"]["filters"]
    assert sent == {"map_tier": {"min": 16}}
    assert priced.map_stats == ("tier 16+",)


def test_a_sixteens_floor_is_the_cheapest_listed_not_the_capped_samples(tmp_path):
    """Past 10,000 matches the site cuts the list before it sorts it. Live,
    every Tier 16 "from 73 ex" while 7,700 of them asked 40 or less, from 29.
    So the floor is asked again under each low until the answer fits."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    class Cut:
        """The low the site shows for each price ceiling, and its count."""

        def __init__(self):
            self.ceilings = []

        def search(self, query):
            filters = query["query"]["filters"]
            if set(filters["map_filters"]["filters"]) != {"map_tier"}:
                return "q1", [], 0
            top = (filters.get("trade_filters", {}).get("filters", {})
                   .get("price", {}).get("max"))
            self.ceilings.append(top)
            low, count = {None: (73.0, 10000), 73.0: (44.0, 10000)}.get(top, (29.0, 4))
            self.low = low
            return "q2", [f"h{i}" for i in range(min(count, 10))], count

        def fetch(self, query_id, hashes):
            return [Listing(amount=self.low, currency="exalted", account="a")
                    for _ in hashes]

    trade = Cut()
    priced = price_item(
        load("RareMapFakeAllProps"), {}, {"exalted": 1.0}, MODS, BASES, UNIQUES,
        NOTABLES, trade, Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    assert trade.ceilings == [None, 73.0, 44.0]
    assert priced.tag == "waystone-floor"
    assert priced.price_ex == 29.0
    assert priced.confidence == "firm", "thousands are listed; four are the cheapest"
    assert priced.listings == 10, "the dearer sample fills up what four leave short"


@pytest.mark.parametrize("allowed,price,matches", [(2, None, 0), (3, 73.0, 10000)])
def test_a_lockout_while_looking_for_the_floor_keeps_what_was_found(
        tmp_path, allowed, price, matches):
    """The stone's own searches went through and the floor's did not: one row
    without a floor, not an error in place of the whole answer."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.session import SearchDown
    from sox.ggg.trade import Listing

    class RunsOut:
        calls = 0

        def search(self, query):
            self.calls += 1
            if self.calls > allowed:
                raise SearchDown(239)
            tier_only = set(query["query"]["filters"]["map_filters"]["filters"]) == {"map_tier"}
            return ("q2", ["h"] * 10, 10000) if tier_only else ("q1", [], 0)

        def fetch(self, query_id, hashes):
            return [Listing(amount=73.0, currency="exalted", account="a") for _ in hashes]

    priced = price_item(
        load("RareMapFakeAllProps"), {}, {"exalted": 1.0}, MODS, BASES, UNIQUES,
        NOTABLES, RunsOut(), Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=1, force=False),
    )
    assert (priced.price_ex, priced.matches) == (price, matches)
    assert priced.tag == ("waystone-floor" if price else "unpriced:above-market")


def test_a_sixteens_capped_search_keeps_the_sample_not_the_book(tmp_path):
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    class Capped:
        def search(self, query):
            return "q1", [f"h{i}" for i in range(10)], 10000

        def fetch(self, query_id, hashes):
            return [Listing(amount=100.0, currency="exalted", account="a")
                    for _ in hashes]

    class BaitBook:
        def ids(self):
            return {"Waystone (Tier 16)": "waystone-16"}

        def book(self, item_id, have="exalted"):
            raise AssertionError("a sixteen is never priced off the book")

    priced = price_item(
        load("RareMapFakeAllProps"), {}, {"exalted": 1.0}, MODS, BASES, UNIQUES,
        NOTABLES, Capped(), Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=BaitBook(),
    )
    assert priced.source == "trade"
    assert priced.price_ex == 100.0


def test_a_stone_under_the_search_gate_is_not_searched(tmp_path):
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.valuation.waystones import loot_score

    class NoSearch:
        def search(self, query):
            raise AssertionError("under every cliff is the book's to price")

        fetch = search

    item = load("GhostExpedition")
    assert loot_score(item) == (65, "run it")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, NoSearch(),
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    assert priced.source == "unpriced" and priced.tag == "unpriced:no-book"


def test_a_searched_stone_with_no_comparable_falls_back_to_the_book_as_a_floor(tmp_path):
    """Nothing at least as good is listed, on all its totals or on the one that
    sells it: that is what the search says, and it is worth knowing. But the stone is still at
    least a Waystone (Tier 15), and the book by tier is the floor. (A
    sixteen's book is bait; it falls to a tier-only search instead.)"""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.exchange import Book, Offer

    class NothingListed:
        def search(self, query):
            return "q1", [], 0

        def fetch(self, query_id, hashes):
            return []

    class BulkBook:
        def ids(self):
            return {"Waystone (Tier 15)": "waystone-15"}

        def book(self, item_id, have="exalted"):
            if item_id == "waystone-15" and have == "exalted":
                return Book([Offer(ratio=24.0, stock=500)], 2501)
            return Book([], 0)

    item = load("SellableMap")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES,
        NothingListed(), Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=BulkBook(),
    )
    assert priced.source == "exchange"
    assert priced.tag == "waystone-floor"
    assert priced.price_ex == 24.0
    assert priced.map_stats == ("tier 15+", "item rarity 84%+"), \
        "what the search asked is still shown"
    assert priced.loot == (83, "juice it")


def test_with_the_search_down_a_stone_keeps_its_loot_and_its_book(tmp_path):
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.exchange import Book, Offer

    class Down:
        def down(self):
            return 1700.0

        def search(self, query):
            raise AssertionError("search is down; it must not be called")

        fetch = search

    class BulkBook:
        def ids(self):
            return {"Waystone (Tier 15)": "waystone-15"}

        def book(self, item_id, have="exalted"):
            if item_id == "waystone-15" and have == "exalted":
                return Book([Offer(ratio=24.0, stock=500)], 2501)
            return Book([], 0)

    item = load("SellableMap")   # for sale: would search, if it could
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, Down(),
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=BulkBook(),
    )
    assert priced.source == "exchange" and priced.price_ex == 24.0
    assert priced.loot == (83, "juice it")
    assert priced.search_down == 1700.0
