"""The rows a price is read off: the unit, the rounding and every caveat.

A caveat that goes missing leaves a weak number looking like a firm one, and
one that shows on every item stops being read.
"""

import re

import pytest

from sox import price_text
from sox.price_text import fmt_price, fmt_row
from sox.report import PricedItem, render
from sox.valuation.classify import ItemClass
from sox.valuation.trade_pricer import SEARCH_CAP
from sox.valuation.worth import Worth

RATES = {"exalted": 1.0, "chaos": 33.0, "divine": 300.0}
ITEM = {"name": "Doom Shield", "baseType": "Tower Shield"}


def rows(source="trade", price=10.0, rates=RATES, item=ITEM, **more) -> str:
    priced = PricedItem(name="Doom Shield", item_class=ItemClass.GEAR, price_ex=price,
                        source=source, **{"tag": "exact", **more})
    return re.sub(r"\x1b\[[\d;]*m", "", render(item, priced, rates))


@pytest.mark.parametrize("ex, said", [
    (None, "—"), (0.0, "0 ex"), (0.25, "0.25 ex"), (99.99, "99.99 ex"), (100.0, "100 ex"),
    (299.0, "299 ex"), (300.0, "1 div"), (450.0, "1.5 div"), (30_300.0, "101 div"),
    (375_000.0, "1,250 div"),
])
def test_a_price_is_said_in_the_largest_unit_it_fills(ex, said):
    assert fmt_price(ex, RATES) == said


@pytest.mark.parametrize("rates", [{}, {"divine": 0.0}, {"divine": None}])
def test_without_a_divine_rate_everything_stays_in_exalted(rates):
    assert fmt_price(450.0, rates) == "450 ex"
    assert fmt_row([450.0, None], rates) == ["450 ex", "—"]
    assert price_text.roughly(450.0, rates) == "500 ex"


@pytest.mark.parametrize("values, said", [
    ([299.0, 600.0], ["299 ex", "600 ex"]),
    ([300.0, 150.0], ["1 div", "0.5 div"]),
    ([None, 300.0], ["—", "1 div"]),
    ([None, None], ["—", "—"]),
])
def test_a_row_takes_its_unit_from_its_first_price(values, said):
    assert fmt_row(values, RATES) == said


@pytest.mark.parametrize("ex, roughly", [
    (299.0, "300 ex"), (300.0, "1 div"), (1234.0, "4 div"),
])
def test_an_estimate_is_rounded_after_its_unit_is_chosen(ex, roughly):
    assert price_text.roughly(ex, RATES) == roughly


@pytest.mark.parametrize("confidence, listings, said", [
    ("very-thin", 1, "only 1 similar listing:"),
    ("very-thin", 2, "only 2 similar listings:"),
    ("thin", 4, "THIN    only 4 similar listings"),
    ("firm", 9, None),
])
def test_a_weak_sample_is_said_before_its_price(confidence, listings, said):
    text = rows(confidence=confidence, listings=listings)
    if said is None:
        assert "!!" not in text
    else:
        assert text.count("!!") == 1
        assert text.index(said) < text.index("  market ")


def test_the_market_row_shows_only_the_prices_there_are():
    assert "low 10 ex\n" in rows(listings=9)
    assert "low 10 ex  ·  25th 20 ex  ·  median 40 ex\n" in rows(
        listings=9, p25_ex=20.0, median_ex=40.0)


@pytest.mark.parametrize("listings, matches, said", [
    (10, 11, "cheapest 10 of 11\n"),
    (10, 10, "             10 listed\n"),
    (10, 0, "             10 listed\n"),
])
def test_the_count_that_supports_the_price_is_the_one_found(listings, matches, said):
    assert said in rows(listings=listings, matches=matches) + "\n"


@pytest.mark.parametrize("more, said", [
    ({"from_cache": True}, "9 listed · cached"),
    ({"rune_inflated": 3}, "3 rune-only skipped"),
    ({"relax_used": 1}, "widened once, so a floor"),
    ({"matches": SEARCH_CAP}, "100,000+ · only a sample"),
    ({"skewed": True, "p25_ex": 60.0, "median_ex": 120.0},
     "low is 12x under the median: go by the 25th"),
    ({"search_down": 90.0}, "without the search (back in 2 min)"),
    ({"exchange_down": 240.0}, "without the exchange (back in 4 min)"),
])
def test_a_caveat_shows_when_it_holds_and_only_then(more, said):
    assert said in rows(listings=9, **more)
    assert said not in rows(listings=9)


@pytest.mark.parametrize("more, said", [
    ({"tag": "mods-only"}, "not searched: go by the ask above"),
    ({"tag": "unpriced:search-down", "search_down": 180.0},
     "not priced: search down, 3 min left"),
    ({"tag": "unpriced:search-down", "search_down": 180.0,
      "worth": Worth(90.0, (), (), 3.0, 500, "2026-12-26")},
     "not priced: search down, 3 min left, go by the ask above"),
    ({"tag": "unpriced:no-index"}, "not priced: the price index does not list it"),
    ({"tag": "unpriced:no-book"}, "not priced: nobody trades this tier in bulk"),
    ({"tag": "unpriced:unknown-class"}, "not priced: sox does not know this kind of item"),
    ({"tag": "unpriced:no-category:Fishing Rods"},
     "not priced: sox does not know where the trade site files 'Fishing Rods'"),
    ({"tag": None}, "not priced: unknown"),
    ({"tag": "unpriced:above-market"}, "price it by hand"),
    ({"tag": "unpriced:above-market", "worth": Worth(90.0, (), (), 3.0, 500, "2026-12-26")},
     "nothing as good is listed: go by the ask above"),
    ({"tag": "unpriced:no-index", "exchange_down": 60.0},
     "exchange not read (back in 1 min)"),
])
def test_an_item_without_a_price_says_why(more, said):
    text = rows(source="unpriced", price=None, **more)
    assert said in text
    assert "without the" not in text


def test_a_book_shows_its_depth_and_its_spread():
    text = rows("exchange", 10.0, offers=1200, stock=34_000, bid_ex=8.0, ask_ex=12.0)
    assert "exchange   10 ex   (1,200 offers, 34,000 in stock)\n" in text
    assert "bid 8 ex  ·  ask 12 ex" in text
    assert "no bids" not in text


@pytest.mark.parametrize("more, one_sided", [
    ({"offers": 5, "ask_ex": 12.0}, True),
    ({"offers": 0, "ask_ex": 12.0}, False),     # fills: no book was read
    ({"offers": 5}, False), ({"offers": 5, "bid_ex": 8.0}, False),
])
def test_an_ask_with_no_bid_is_said_only_of_a_book(more, one_sided):
    text = rows("exchange", 10.0, **more)
    assert ("no bids" in text) is one_sided
    assert "bid " not in text.replace("bidding", "")


@pytest.mark.parametrize("more, said", [
    ({"quoted": "fills", "traded_ex": 38_000.0}, "traded in game: 38,000 ex"),
    ({"tag": "waystone-floor"}, "its tier's bulk price, yours is worth more"),
    ({"tag": "capped-search"}, "100,000+ are listed"),
])
def test_an_exchange_price_names_where_it_came_from(more, said):
    assert said in rows("exchange", **more)
    assert said not in rows("exchange", tag=None, quoted="exalted")


@pytest.mark.parametrize("quantity, listed, thin", [
    (0, None, False), (19, "(19 listed)", True), (20, "(20 listed)", False),
    (1500, "(1,500 listed)", False),
])
def test_an_index_price_on_few_listings_is_weak(quantity, listed, thin):
    text = rows("index", quantity=quantity)
    assert ("listed)" in text) is (listed is not None) and (listed or "") in text
    assert ("a weak price" in text) is thin


@pytest.mark.parametrize("roll, best, said, above", [
    (0.75, 0.9, "75th percentile (well rolled)", True),
    (0.74, 0.75, "74th percentile (average overall, best 75th)", False),
    (0.74, 0.74, "74th percentile (average roll)", False),
    (0.26, None, "26th percentile (average roll)", False),
    (0.25, 0.5, "25th percentile (poorly rolled)", False),
    (0.0, 1.0, "0th percentile (average overall, best 100th)", False),
])
def test_the_roll_says_whether_the_index_price_is_your_copys(roll, best, said, above):
    text = rows("index", roll_pct=roll, best_roll_pct=best)
    assert said in text
    assert ("worth more than the index" in text) is above
    assert "rolls " not in rows("index")


@pytest.mark.parametrize("price, source, off", [
    (10.0, "trade", "low"), (10.0, "index", "mods"), (None, "unpriced", "mods"),
])
def test_only_a_listing_the_search_found_leads_the_ask(price, source, off):
    worth = Worth(90.0, (), (), 3.0, 500, "2026-12-26")
    assert f"even odds, by the {off}" in rows(source, price, worth=worth)


def test_the_warning_starts_past_sixty_four_times_the_low():
    def text(times):
        return rows(listings=9, worth=Worth(10.0 * times, (), (), 3.0, 500, "2026-12-26"))
    assert "try that first" not in text(64)
    assert "try that first" in text(64.1)


def test_a_plain_answer_has_no_row_more_than_it_needs():
    """Whole, so that a caveat with nothing behind it ("0 skipped") shows."""
    assert rows(listings=9, item_class_name="Shields").splitlines() == [
        "Doom Shield  [Tower Shield]",
        "  type       Shields",
        "  market     low 10 ex",
        "             9 listed"]
    assert rows("exchange", tag=None).splitlines()[2:] == ["  exchange   10 ex"]
    assert rows("index").splitlines()[2:] == ["  index      10 ex"]


def test_the_small_print_takes_as_few_lines_as_it_fits_on():
    """Five lines said this until 2027-01-01 (owner rule: the same, in less text)."""
    found = dict(price=1.0, listings=17, matches=145, relax_used=3, tag="relaxed:3",
                 rungs=((3, 5, (5.0, 8.0, 18.76, 343.0, 563.0)),))
    assert rows(rune_inflated=3, from_cache=True, **found).splitlines()[3:] == [
        "             cheapest 17 of 145 · widened 3 times, so a floor · 3 rune-only skipped"
        " · cached",
        "  tighter    all 3 stats   5 listed: 5, 8, 18.76, 343, 563 ex"]
    full = rows(rune_inflated=3, from_cache=True, skewed=True, p25_ex=20.0, median_ex=45.0,
                **found).splitlines()
    assert full[3:5] == [
        "             low is 45x under the median: go by the 25th · cheapest 17 of 145",
        "             widened 3 times, so a floor · 3 rune-only skipped · cached"]
    assert max(map(len, full)) <= 97


def test_the_stats_searched_go_under_the_buyer_they_were_chosen_for():
    text = rows(listings=9, searched_group="defence", searched_stats=("a", "b"),
                query_stats=("life 90+", "armour 200+"))
    assert "  searched   as defence · life 90+\n             armour 200+\n" in text
    for more in ({"searched_group": "defence"}, {"searched_stats": ("a",)}):
        assert "  searched   life 90+\n" in rows(listings=9, query_stats=("life 90+",), **more)


def test_both_sides_of_a_divine_book_wear_the_divine_colour():
    def lit(bid, ask):
        text = render(ITEM, PricedItem(
            name="X", item_class=ItemClass.CURRENCY, price_ex=bid, source="exchange",
            tag=None, bid_ex=bid, ask_ex=ask), RATES)
        return next(line for line in text.splitlines() if "bid " in line)
    assert lit(600.0, 900.0).count(price_text.MARKET_DIV) == 2
    assert lit(6.0, 9.0).count(price_text.MARKET_DIV) == 0
    assert lit(6.0, 9.0).count(price_text.MARKET) == 2
