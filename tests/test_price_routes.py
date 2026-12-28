"""Which source prices an item, and what the report is told about it.

The search and the exchange are scripted here; what is tested is the choice
between them. A wrong turn still prints a price, only from the wrong market.
"""

import types
from dataclasses import replace
from pathlib import Path

import pytest

from sox import cli, itemtext, pricing, report
from sox.ggg.session import SearchDown
from sox.scout import IndexEntry
from sox.valuation.exchange_pricer import BulkPrice
from sox.valuation.trade_pricer import TradeResult

FIXTURES = Path(__file__).parent / "fixtures" / "items"
RATES = {"exalted": 1.0, "divine": 320.0}
BOOK = BulkPrice(7.0, 40, 900, 8.0, 6.0, "divine", 55.0)
FOUND = TradeResult(12.0, 30.0, "exact", 10, 2, matches=40, p25_ex=15.0, relax_used=1,
                    from_cache=True, rune_inflated=3, skewed=True, confidence="thin")
NOTHING = TradeResult(None, None, "unpriced:above-market", 0, 2)
CAPPED = TradeResult(1.0, 1.0, "exact", 10, 1, matches=report.SEARCH_CAP)

FIFTEEN, SIXTEEN, POOR = "JuicyMap", "RareMapFakeAllProps", "RareMap"
BOOK_FIELDS = {"price_ex": 7.0, "source": "exchange", "offers": 40, "stock": 900,
               "ask_ex": 8.0, "bid_ex": 6.0, "quoted": "divine", "traded_ex": 55.0}


@pytest.fixture
def price(monkeypatch):
    """`price(fixture, searches=[...], book=...)`: the result, what was
    searched (the `only` of each) and which books were read."""
    def run(name, searches=(), book=None, *, trade=True, exchange=True, down=0.0,
            index=None, ids=(), cfg=None, item=None):
        answers, asked, read = iter(searches), [], []

        def answer(value):
            if isinstance(value, Exception):
                raise value
            return value

        def search(*_args, **kw):
            asked.append(kw)
            return answer(next(answers))

        def read_book(name_, *_args, **_kw):
            read.append(name_)
            return answer(book)

        monkeypatch.setattr(pricing, "price_by_search", search)
        monkeypatch.setattr(pricing, "price_by_exchange", read_book)
        item = item or itemtext.parse((FIXTURES / f"{name}.txt").read_text())
        priced = pricing.price_item(
            item, index or {}, RATES, cli.build_index(cli.load_mods()),
            cli.load_bases(), cli.load_uniques(), cli.load_notables(),
            types.SimpleNamespace(down=lambda: down) if trade else None, None,
            cfg or types.SimpleNamespace(status="any", max_searches=4, force=False),
            types.SimpleNamespace(ids=lambda: dict.fromkeys(ids)) if exchange else None)
        return priced, asked, read
    return run


def has(priced, **fields):
    assert {name: getattr(priced, name) for name in fields} == fields


def test_gear_is_priced_by_the_search_and_carries_all_it_said(price):
    priced, asked, read = price("RareItem", [FOUND])
    has(priced, price_ex=12.0, source="trade", tag="exact", listings=10, matches=40,
        median_ex=30.0, p25_ex=15.0, searches_used=2, relax_used=1, from_cache=True,
        rune_inflated=3, skewed=True, confidence="thin", category="weapon.bow",
        item_class_name="Bows", search_down=0.0, exchange_down=0.0)
    assert priced.worth is not None and priced.query_stats
    assert (asked[0]["only"], asked[0]["max_searches"], asked[0]["base_only"]) == (
        None, 4, False)
    assert len(asked) == 1 and read == []


def test_gear_nothing_like_it_is_listed_has_no_price(price):
    priced, _, _ = price("RareItem", [NOTHING])
    has(priced, price_ex=None, source="unpriced", tag="unpriced:above-market")


def test_a_magic_item_is_searched_as_a_base(price):
    _, asked, _ = price("MagicItem", [FOUND])
    assert asked[0]["base_only"] is True


def test_what_the_index_prices_is_not_searched_unless_forced(price):
    index = {"Rondel of Fragility": IndexEntry("Rondel of Fragility", 5.0, 80, {})}
    priced, asked, read = price("RondelOfFragility", [FOUND], index=index)
    if not asked:
        has(priced, price_ex=5.0, source="index", quantity=80)
        assert read == ["Rondel of Fragility"], "the exchange is asked before the index"
    forced = types.SimpleNamespace(status="any", max_searches=4, force=True)
    priced, asked, _ = price("RondelOfFragility", [FOUND], index=index, cfg=forced)
    assert len(asked) == 1
    has(priced, price_ex=12.0, source="trade")


@pytest.mark.parametrize("trade, down, tag", [
    (True, 300.0, "unpriced:search-down"), (False, 0.0, "mods-only"),
])
@pytest.mark.parametrize("liked", [True, False])
def test_a_rare_that_cannot_be_searched_keeps_its_mods_price(price, monkeypatch, liked,
                                                             trade, down, tag):
    """Whatever the score thinks of it: "JUNK" stood under "about 67 ex"."""
    real = pricing.candidates.assess
    monkeypatch.setattr(pricing.candidates, "assess", lambda *args, **kw: replace(
        real(*args, **kw), should_search=liked))
    priced, asked, _ = price("RareItem", trade=trade, down=down)
    assert asked == []
    has(priced, price_ex=None, source="unpriced", search_down=down)
    assert priced.worth is not None and priced.counted_ex == priced.worth.price_ex
    assert priced.tag == tag


def test_a_lockout_in_the_middle_of_an_item_is_reported(price):
    priced, asked, _ = price("RareItem", [SearchDown(400.0)])
    assert len(asked) == 1
    has(priced, price_ex=None, search_down=400.0)


def test_a_thing_the_exchange_lists_is_not_searched(price):
    priced, asked, read = price("Breachstone", [FOUND], BOOK, ids=["Breachstone"])
    has(priced, tag=None, category="map.breachstone", **BOOK_FIELDS)
    assert asked == [] and read == ["Breachstone"]


def test_a_book_with_no_answer_leaves_it_to_the_search(price):
    priced, asked, _ = price("Breachstone", [FOUND], None, ids=["Breachstone"])
    has(priced, price_ex=12.0, source="trade")
    assert len(asked) == 1


def test_currency_goes_to_the_book_then_to_the_index(price):
    name = "Omen of Sinistral Crystallisation"
    index = {name: IndexEntry(name, 5.0, 80, {})}
    priced, _, _ = price("OmenSinistral", book=BOOK, index=index)
    has(priced, tag=None, **BOOK_FIELDS)
    priced, _, _ = price("OmenSinistral", index=index)
    has(priced, price_ex=5.0, source="index", quantity=80)
    priced, _, read = price("OmenSinistral", index=index, exchange=False)
    has(priced, price_ex=5.0, source="index")
    assert read == []


def test_a_book_that_is_locked_out_is_said_and_the_index_answers(price):
    name = "Omen of Sinistral Crystallisation"
    priced, _, _ = price("OmenSinistral", book=SearchDown(61.0),
                         index={name: IndexEntry(name, 5.0, 80, {})})
    has(priced, price_ex=5.0, source="index", exchange_down=61.0)


@pytest.mark.parametrize("ranges, roll", [
    ({"+20 to maximum Life": (20.0, 10.0, 20.0)}, 1.0), ({}, 0.2),
])
def test_an_index_price_says_how_this_copy_rolled(price, ranges, roll):
    """Off the item's own ranges, and off the index's template without them."""
    item = {"itemClass": "Amulets", "rarity": "Unique", "name": "Old Charm",
            "baseType": "Lapis Amulet", "frameType": 3, "identified": True,
            "explicitMods": ["+20 to maximum Life"], "modRanges": ranges}
    entry = IndexEntry("Old Charm", 5.0, 80, {"explicit_mods": ["+(0-100) to maximum Life"]})
    priced, _, _ = price("", item=item, index={"Old Charm": entry}, trade=False)
    has(priced, source="index", roll_pct=pytest.approx(roll),
        best_roll_pct=pytest.approx(roll))


# --- waystones -----------------------------------------------------------


def test_a_poor_stone_is_its_tiers_book_and_costs_no_search(price):
    priced, asked, read = price(POOR, [FOUND], BOOK)
    has(priced, tag="waystone", category="map.waystone", loot=(31, "reroll"), **BOOK_FIELDS)
    assert asked == [] and read == ["Waystone (Tier 14)"]
    priced, asked, _ = price(POOR, [FOUND], None)
    has(priced, price_ex=None, tag="unpriced:no-book", loot=(31, "reroll"))
    priced, _, read = price(POOR, exchange=False)
    has(priced, price_ex=None, tag="unpriced:no-book")
    assert read == []


def test_a_good_stone_is_searched_until_a_question_answers(price):
    priced, asked, _ = price(FIFTEEN, [FOUND])
    assert len(asked) == 1 and len(asked[0]["only"]) == 4
    has(priced, price_ex=12.0, source="trade", searches_used=2, loot=(107, "chase"))
    priced, asked, _ = price(FIFTEEN, [NOTHING, FOUND])
    assert asked[1]["only"] == ("Monster Rarity",)
    has(priced, price_ex=12.0, searches_used=4)
    assert len(priced.map_stats) == 2, "the tier and the one total it was priced on"


def test_a_good_fifteen_nothing_matches_falls_to_its_book(price):
    priced, asked, read = price(FIFTEEN, [NOTHING, NOTHING], BOOK)
    has(priced, tag="waystone-floor", loot=(107, "chase"), **BOOK_FIELDS)
    assert len(asked) == 2 and read == ["Waystone (Tier 15)"]
    for more in ({"book": None}, {"exchange": False}):
        priced, _, _ = price(FIFTEEN, [NOTHING, NOTHING], **more)
        has(priced, price_ex=None, tag="unpriced:above-market", searches_used=4)


def test_a_good_sixteen_nothing_matches_falls_to_its_tier_never_its_book(price):
    """The book of a sixteen is one account's wall at 1 ex."""
    priced, asked, read = price(SIXTEEN, [NOTHING, NOTHING, FOUND], BOOK)
    has(priced, price_ex=12.0, source="trade", tag="waystone-floor", searches_used=6,
        listings=10, matches=40, median_ex=30.0, p25_ex=15.0, confidence="thin",
        skewed=True, from_cache=True, loot=(86, "juice it"))
    assert (asked[2]["only"], asked[2]["max_searches"], asked[2]["true_low"]) == ((), 1, True)
    assert read == []


@pytest.mark.parametrize("floor", [NOTHING, SearchDown(90.0)])
def test_a_sixteen_without_a_floor_keeps_the_first_answer(price, floor):
    priced, _, read = price(SIXTEEN, [NOTHING, NOTHING, floor], BOOK)
    has(priced, price_ex=None, tag="unpriced:above-market")
    assert read == []


def test_a_capped_search_gives_way_to_the_book_except_for_a_sixteen(price):
    priced, _, read = price(FIFTEEN, [CAPPED], BOOK)
    has(priced, tag="capped-search", loot=(107, "chase"), **BOOK_FIELDS)
    priced, _, read = price(SIXTEEN, [CAPPED], BOOK)
    has(priced, price_ex=1.0, source="trade", tag="exact")
    assert read == []
    for more in ({"book": None}, {"exchange": False}):
        priced, _, _ = price(FIFTEEN, [CAPPED], **more)
        has(priced, price_ex=1.0, source="trade", matches=report.SEARCH_CAP)


def test_one_match_under_the_cap_is_still_a_search(price):
    under = TradeResult(1.0, 1.0, "exact", 10, 1, matches=report.SEARCH_CAP - 1)
    priced, _, read = price(FIFTEEN, [under], BOOK)
    has(priced, price_ex=1.0, source="trade")
    assert read == []


def test_a_good_stone_during_a_lockout_is_its_book_and_says_so(price):
    priced, asked, _ = price(FIFTEEN, [FOUND], BOOK, down=120.0)
    has(priced, tag="waystone", search_down=120.0, **BOOK_FIELDS)
    assert asked == []
    priced, _, read = price(SIXTEEN, [FOUND], BOOK, down=120.0)
    has(priced, price_ex=None, tag="unpriced:no-book", search_down=120.0)
    assert read == []


# --- nothing to go on ----------------------------------------------------


@pytest.mark.parametrize("item, tag", [
    ({"itemClass": "Fishing Rods", "rarity": "Magic", "baseType": "Old Rod", "frameType": 1},
     "unpriced:no-category:Fishing Rods"),
    ({"itemClass": None, "rarity": None, "baseType": "Odd Thing"}, "unpriced:"),
])
def test_what_has_no_market_says_which_gap_it_fell_in(price, item, tag):
    priced, asked, _ = price("", item=item)
    assert asked == [] and priced.price_ex is None
    assert priced.tag.startswith(tag)


@pytest.mark.parametrize("should, down, tag", [
    (False, 0.0, "junk"), (False, 90.0, "junk"),
    (True, 90.0, "unpriced:search-down"), (True, 0.0, "unpriced:no-index"),
])
def test_a_verdict_is_junk_only_when_the_score_said_so(price, monkeypatch, should, down, tag):
    """Junk is a judgement on the item, so a lockout must not be told as one."""
    real = pricing.candidates.assess
    monkeypatch.setattr(pricing.candidates, "assess", lambda *args, **kw: replace(
        real(*args, **kw), should_search=should))
    item = {"itemClass": "Bows", "rarity": "Magic", "baseType": "Rider Bow", "frameType": 1}
    priced, _, _ = price("", item=item, trade=bool(down), down=down)
    has(priced, tag=tag, search_down=down)


def test_an_unidentified_rare_has_no_mods_price_and_is_not_junk(price):
    """Its mods are there and not known. Priced on none of them a wand read
    31 ex, and no unidentified rare was ever in the listings behind that."""
    item = itemtext.parse((FIXTURES / "UnidentifiedBase.txt").read_text())
    for searches, down, tag, ex in (([], None, "unpriced:unidentified", None),
                                    ([], 90.0, "unpriced:search-down", None),
                                    ([FOUND], 0.0, "exact", 12.0)):
        priced, _, _ = price("UnidentifiedBase", searches, trade=down is not None,
                             down=down or 0.0)
        has(priced, worth=None, price_ex=ex, counted_ex=ex, tag=tag)
        text = report.render(item, priced, RATES)
        assert "  mods       not known yet — the item is unidentified\n" in text
        assert "list at" not in text and "JUNK" not in text


@pytest.mark.parametrize("name, searches, book, said", [
    (FIFTEEN, [NOTHING, SearchDown(300.0)], BOOK, "priced without it"),
    (FIFTEEN, [NOTHING, SearchDown(300.0)], None, "only part of it was asked"),
    (SIXTEEN, [NOTHING, NOTHING, SearchDown(300.0)], BOOK, "only part of it was asked"),
])
def test_a_lockout_between_two_questions_about_a_stone_is_said(price, name, searches,
                                                               book, said):
    """Unsaid, "nothing as good is listed" reads as the answer to both."""
    item = itemtext.parse((FIXTURES / f"{name}.txt").read_text())
    priced, _, _ = price(name, searches, book)
    has(priced, search_down=300.0)
    assert f"search down, 5 min left — {said}" in report.render(item, priced, RATES)
    whole, _, _ = price(name, [NOTHING] * 3, book)
    assert "search down" not in report.render(item, whole, RATES)
