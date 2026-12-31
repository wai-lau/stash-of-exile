"""Which market answers for an item, and what is said when one is down."""

from pathlib import Path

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


def test_the_rungs_walked_before_the_price_are_kept_with_their_listings(tmp_path):
    """A rung too thin to price on is still an answer: Onslaught Bond's
    rung 2 found ONE belt, at 35 divine, and the report never said so —
    the ladder widened past it to 3,087 belts at 1 ex and threw it away.
    Every rung walked before the winner comes back with how many stats
    it asked for, how many listings matched, and their prices."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    class Ladder:
        def __init__(self):
            self.stats: list[int] = []

        def search(self, query):
            self.stats.append(sum(len(g["filters"]) for g in query["query"]["stats"]))
            k = len(self.stats)
            if k == 1:
                return "q1", [], 0
            if k == 2:
                return "q2", ["h1"], 1
            return "q3", [f"h{i}" for i in range(12)], 12

        def fetch(self, query_id, hashes):
            if query_id == "q2":
                return [Listing(amount=3406.0, currency="exalted", account="a")]
            return [Listing(amount=2.0, currency="exalted", account="a")
                    for _ in hashes]

    class EmptyExchange:
        def ids(self):
            return {}

    trade = Ladder()
    priced = price_item(
        load("TriResMinionBelt"), {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES,
        trade, Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=EmptyExchange(),
    )
    assert priced.source == "trade" and priced.price_ex == 2.0
    assert trade.stats[0] > trade.stats[1] > trade.stats[2], "each rung asks for less"
    assert priced.rungs == ((trade.stats[0], 0, ()), (trade.stats[1], 1, (3406.0,)))


def test_a_capped_search_with_no_book_keeps_the_sample_and_its_note(tmp_path):
    """Gear has no bulk book, so a capped gear search keeps the trade answer
    — the render already brands it a sample."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    class CappedRung:
        def search(self, query):
            return "q1", [f"h{i}" for i in range(100)], 100_000

        def fetch(self, query_id, hashes):
            return [Listing(amount=1.0, currency="exalted", account="a")
                    for _ in hashes]

    class EmptyExchange:
        def ids(self):
            return {}

    item = load("RareItem")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES,
        CappedRung(), Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=True),
        exchange=EmptyExchange(),
    )
    assert priced.source == "trade"
    assert priced.matches == 100_000


def test_with_the_search_down_gear_is_priced_without_it(tmp_path):
    """Search is in a lockout: the item is not queued behind it, it is
    priced with what is left — the index, the book, the loot score — and
    says the search was down."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item

    class Down:
        def down(self):
            return 1700.0

        def search(self, query):
            raise AssertionError("search is down; it must not be called")

        fetch = search

    item = load("RareItem")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, Down(),
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=True),
    )
    assert priced.source == "unpriced"
    assert priced.tag == "unpriced:search-down"
    assert priced.search_down == 1700.0


def test_an_exchange_listed_item_is_priced_off_its_book_not_the_search(tmp_path):
    """A plain Breachstone searched clean matched zero listings and was
    reported "above market — may be the good one", advice written for gear.
    An item the exchange lists by name is a commodity: breachstones change
    hands on the currency exchange, so the bulk book answers and the trade
    search is never sent."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.exchange import Book, Offer

    class NoSearch:
        def search(self, query):
            raise AssertionError("an exchange-listed item must not be searched")

        fetch = search

    class BulkBook:
        def ids(self):
            return {"Breachstone": "breachstone"}

        def book(self, item_id, have="exalted"):
            if item_id == "breachstone" and have == "exalted":
                return Book([Offer(ratio=60.0, stock=300)], 900)
            return Book([], 0)

    item = load("Breachstone")
    priced = price_item(
        item, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES,
        NoSearch(), Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=BulkBook(),
    )
    assert priced.source == "exchange"
    assert priced.price_ex == 60.0
    assert priced.category == "map.breachstone"


def test_one_sellers_book_does_not_outrank_the_index(tmp_path):
    """Omen of Sinistral Crystallisation, live: the exalted book was empty,
    the divine book was one seller holding one unit at 468 divine, and the
    headline read 468 div over a "thin book" caveat while the game's own
    exchange filled the omen at a twelfth of a divine. The exchange answers
    first for anything it lists, so a book it cannot price on must decline
    outright, and the index answers instead."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.exchange import Book, Offer
    from sox.scout import IndexEntry

    class OneSeller:
        def ids(self):
            return {"Omen of Sinistral Crystallisation":
                    "omen-of-sinistral-crystallisation"}

        def book(self, item_id, have="exalted"):
            if have == "divine" and item_id == "omen-of-sinistral-crystallisation":
                return Book([Offer(ratio=468.0, stock=1)], 1)
            return Book([], 0)

    index = {"Omen of Sinistral Crystallisation":
             IndexEntry("Omen of Sinistral Crystallisation", 275.0, 118, {})}
    priced = price_item(
        load("OmenSinistral"), index, {"exalted": 1.0, "divine": 580.0},
        MODS, BASES, UNIQUES, NOTABLES, None, Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=OneSeller(),
    )
    assert priced.source == "index"
    assert priced.price_ex == 275.0


def test_with_the_exchange_locked_out_a_commodity_is_priced_off_the_index(tmp_path):
    """"ERROR   SearchDown: locked out for 61s", live, for an omen the index
    priced fine. The exchange bucket locks out exactly as the search one
    does — its 429 hands out a minute — but only the search was guarded,
    and the refusal escaped the item entirely. A refused book is set aside
    like a refused search: the item is priced off what is left, and says
    the exchange was down."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.session import SearchDown
    from sox.scout import IndexEntry

    class LockedOut:
        def ids(self):
            return {"Omen of Sinistral Crystallisation":
                    "omen-of-sinistral-crystallisation"}

        def book(self, item_id, have="exalted"):
            raise SearchDown(61.0)

    index = {"Omen of Sinistral Crystallisation":
             IndexEntry("Omen of Sinistral Crystallisation", 275.0, 118, {})}
    priced = price_item(
        load("OmenSinistral"), index, {"exalted": 1.0, "divine": 580.0},
        MODS, BASES, UNIQUES, NOTABLES, None, Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=LockedOut(),
    )
    assert priced.source == "index"
    assert priced.price_ex == 275.0
    assert priced.exchange_down == 61.0
