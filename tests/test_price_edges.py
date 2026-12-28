"""The arithmetic between a page of listings, or an offer book, and a price."""

from pathlib import Path

import pytest

from sox import itemtext
from sox.cache import Cache
from sox.ggg.exchange import Book, Offer
from sox.ggg.session import SearchDown
from sox.ggg.trade import Listing
from sox.scout import STALE_SNAPSHOT_S
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.exchange_pricer import (
    FILL_FLOOR_EX,
    THIN_STOCK,
    exchange_rates,
    fill_floor_ex,
    price_by_exchange,
    stock_weighted_quantile,
)
from sox.valuation.mods import build_index
from sox.valuation.categories import category_for
from sox.valuation.trade_pricer import (
    SEARCH_CAP,
    UNDER_CAP_TRIES,
    _confidence,
    _median,
    _percentile,
    price_by_search,
)

# Five searchable stats, so each of the six rungs asks for one fewer.
ITEM = itemtext.parse(
    (Path(__file__).parent / "fixtures" / "items" / "EnhancementAmulet.txt").read_text())
MODS, NOTABLES = build_index(load_mods()), load_notables()


class Trade:
    """One scripted `(matches, prices)` per search; the last one repeats."""

    def __init__(self, *answers):
        self.answers, self.queries, self.fetched = list(answers), [], []

    def search(self, query):
        self.queries.append(query)
        answer = self._now()
        if answer is SearchDown:
            raise SearchDown(90)
        return "q", [str(i) for i in range(len(answer[1]))], answer[0]

    def fetch(self, query_id, hashes):
        self.fetched.append(len(hashes))
        page = [self._now()[1][int(h)] for h in hashes]
        return [p if isinstance(p, Listing) else Listing(p, "exalted", "a") for p in page]

    def _now(self):
        return self.answers[min(len(self.queries), len(self.answers)) - 1]

    def ceilings(self):
        return [q["query"]["filters"].get("trade_filters", {}).get("filters", {})
                .get("price", {}).get("max") for q in self.queries]


def ask(trade, tmp_path, **more):
    tmp_path.mkdir(exist_ok=True)
    cache = Cache(tmp_path / "c.sqlite")
    return price_by_search(ITEM, category_for(ITEM), MODS, NOTABLES, trade, cache,
                           {"exalted": 1.0, "divine": 300.0}, **more)


def test_how_many_listings_make_a_price_firm():
    assert [_confidence(n) for n in (1, 2, 3, 7, 8)] == [
        "very-thin", "very-thin", "thin", "thin", "firm"]


def test_the_middle_and_the_lower_quarter_of_a_sample():
    assert _median([9, 1, 5]) == 5
    assert _median([4, 1, 2, 9]) == 3
    assert _percentile([4, 3, 2, 1], 0.25) == 2
    assert _percentile([4, 3, 2, 1], 1.0) == 4
    assert _percentile([7], 0.25) == 7


def test_a_firm_first_answer_is_the_whole_item_and_costs_one_search(tmp_path):
    trade = Trade((8, [2, 4, 6, 8]))
    result = ask(trade, tmp_path)
    assert (result.ceiling_ex, result.p25_ex, result.median_ex) == (2, 4, 5)
    assert (result.tag, result.relax_used, result.searches_used) == ("exact", 0, 1)
    assert (result.listings, result.matches, result.confidence) == (4, 8, "firm")
    assert result.rungs == () and result.stats == 5 and not result.from_cache
    assert result.rune_inflated == 0


def test_a_replay_says_so_and_costs_nothing(tmp_path):
    ask(Trade((8, [2, 4, 6, 8])), tmp_path)
    again = Trade((8, [99]))
    result = ask(again, tmp_path)
    assert result.from_cache and result.searches_used == 0 and again.queries == []
    assert result.prices == (2, 4, 6, 8)


@pytest.mark.parametrize("middle,skewed", [(10, False), (10.1, True)])
def test_a_low_ten_times_under_the_middle_is_not_yet_a_dump(tmp_path, middle, skewed):
    result = ask(Trade((8, [1, middle, 50])), tmp_path)
    assert result.skewed is skewed


def test_the_first_thin_answer_is_kept_and_the_walk_told(tmp_path):
    trade = Trade((0, []), (2, [700]), (1, [900]), (0, []))
    result = ask(trade, tmp_path, max_searches=4)
    assert (result.ceiling_ex, result.tag) == (700, "relaxed:1")
    assert (result.relax_used, result.confidence) == (1, "very-thin")
    assert result.searches_used == len(trade.queries) == 4
    assert result.rungs == ((5, 0, ()), (3, 1, (900,)), (2, 0, ()))


def test_the_search_budget_is_a_ceiling(tmp_path):
    trade = Trade((0, []))
    result = ask(trade, tmp_path, max_searches=2)
    assert len(trade.queries) == 2 == result.searches_used
    assert result.tag == "unpriced:above-market" and result.listings == 0


def test_listings_in_a_currency_without_a_rate_are_no_answer(tmp_path):
    odd = Listing(5, "mirror", "a")
    result = ask(Trade((9, [odd]), (9, [odd, Listing(2, "divine", "a")])), tmp_path)
    assert (result.ceiling_ex, result.relax_used, result.listings) == (600, 1, 1)
    assert result.rungs == ((5, 9, ()),)


def test_past_the_cap_the_search_asks_for_the_real_low(tmp_path):
    trade = Trade((SEARCH_CAP, [70, 80, 90]), (SEARCH_CAP, [40, 50]), (12, [30, 40]))
    result = ask(trade, tmp_path, true_low=True)
    assert trade.ceilings() == [None, 70, 40]
    assert result.prices == (30, 40, 50, 70, 80, 90)
    assert (result.ceiling_ex, result.matches, result.searches_used) == (30, 12, 3)
    assert result.confidence == "firm"


def test_the_search_for_the_low_stops_when_it_no_longer_falls(tmp_path):
    trade = Trade((SEARCH_CAP, [70, 80]), (SEARCH_CAP, [70, 70]))
    assert ask(trade, tmp_path, true_low=True).ceiling_ex == 70
    assert len(trade.queries) == 2


def test_the_search_for_the_low_gives_up_after_a_fixed_number_of_tries(tmp_path):
    trade = Trade(*[(SEARCH_CAP, [100 - n]) for n in range(9)])
    result = ask(trade, tmp_path, true_low=True)
    assert len(trade.queries) == 1 + UNDER_CAP_TRIES == 4
    assert result.ceiling_ex == 97 and max(trade.fetched) <= 10


def test_a_low_read_off_a_cut_sample_is_asked_for_again(tmp_path):
    for answer in ((SEARCH_CAP, [70]), SearchDown), ((SEARCH_CAP, [70]), (0, [])):
        assert ask(Trade(*answer), tmp_path, true_low=True).matches == SEARCH_CAP
    fresh = Trade((9, [5]))
    assert ask(fresh, tmp_path, true_low=True).ceiling_ex == 5 and fresh.queries


def test_only_the_cheapest_listings_are_read_and_kept(tmp_path):
    trade = Trade((50, list(range(1, 41))))
    result = ask(trade, tmp_path)
    assert trade.fetched == [10] and result.prices == tuple(range(1, 11))
    trade = Trade((SEARCH_CAP, list(range(100, 140))), (50, list(range(50, 90))))
    result = ask(trade, tmp_path / "b", true_low=True)
    assert trade.fetched == [10, 10] and result.prices == tuple(range(50, 60))


def test_the_last_rung_asks_for_the_base_alone_only_when_allowed(tmp_path):
    trade = Trade((0, []))
    ask(trade, tmp_path)
    assert len(trade.queries) == 6
    trade = Trade((0, []))
    ask(trade, tmp_path / "b", base_only=False)
    assert len(trade.queries) == 5


def test_a_thin_answer_replayed_keeps_the_walk_beside_it(tmp_path):
    script = [(0, []), (2, [700]), (1, [900]), (0, [])]
    first = ask(Trade(*script), tmp_path)
    again = Trade((0, []))
    replay = ask(again, tmp_path)
    assert again.queries == [] and replay.searches_used == 0 and replay.from_cache
    assert (replay.ceiling_ex, replay.tag) == (700, "relaxed:1")
    assert [r[0] for r in replay.rungs] == [r[0] for r in first.rungs]


def test_one_match_under_the_cap_is_a_whole_answer(tmp_path):
    trade = Trade((SEARCH_CAP - 1, [70]))
    ask(trade, tmp_path, true_low=True)
    ask(trade, tmp_path, true_low=True)
    assert len(trade.queries) == 1


def test_without_the_true_low_the_cap_changes_nothing(tmp_path):
    trade = Trade((SEARCH_CAP, [70]))
    assert ask(trade, tmp_path).ceiling_ex == 70
    ask(trade, tmp_path)
    assert len(trade.queries) == 1


# --- the exchange ---------------------------------------------------------


class Exchange:
    """`books` maps (wanted, paid with) to (ratio, stock) pairs."""

    def __init__(self, books):
        self.books, self.read = books, []

    def ids(self):
        return {"Exalted Orb": "exalted", "Divine Orb": "divine", "Chaos Orb": "chaos",
                "Rune": "rune"}

    def book(self, want, have):
        self.read.append((want, have))
        book = self.books.get((want, have), [])
        if book is SearchDown:
            raise SearchDown(90)
        return Book([Offer(*o) for o in book], len(book))


class Fills(dict):
    def __init__(self, age, **fills):
        super().__init__({"Rune": fills["rune"]})
        self._age = age

    def age(self):
        return self._age


def test_the_quantile_is_the_first_offer_to_reach_its_share_of_the_stock():
    book = [Offer(9, 50), Offer(1, 5), Offer(2, 5), Offer(3, 40)]
    assert stock_weighted_quantile(book, 0.10) == 2
    assert stock_weighted_quantile(book, 0.05) == 1
    assert stock_weighted_quantile(book, 0.11) == 3
    assert stock_weighted_quantile(book, 1.0) == 9
    assert stock_weighted_quantile([Offer(4, 0), Offer(3, 0)], 0.10) == 3
    assert stock_weighted_quantile([Offer(4, 1)], 0.10) == 4
    assert stock_weighted_quantile([], 0.10) is None


def test_the_floor_under_a_fill_is_the_higher_of_value_and_units():
    assert fill_floor_ex(1) == FILL_FLOOR_EX == 5000
    assert fill_floor_ex(1000) == 20_000


def test_a_book_is_priced_between_its_two_sides():
    price = price_by_exchange("Rune", Exchange({
        ("rune", "exalted"): [(6, 30)], ("exalted", "rune"): [(0.25, 30)]}))
    assert (price.price_ex, price.ask_ex, price.bid_ex) == (5, 6, 4)
    assert (price.offers, price.stock, price.quoted) == (1, 30, "exalted")


def test_a_book_with_no_buyers_is_priced_at_its_ask():
    price = price_by_exchange("Rune", Exchange({("rune", "exalted"): [(6, 30)]}))
    assert (price.price_ex, price.ask_ex, price.bid_ex) == (6, 6, None)


def test_sides_that_meet_are_a_market_and_sides_that_cross_are_not():
    meet = {("rune", "exalted"): [(4, 30)], ("exalted", "rune"): [(0.25, 30)]}
    assert price_by_exchange("Rune", Exchange(meet)).price_ex == 4
    cross = {("rune", "exalted"): [(3.9, 30)], ("exalted", "rune"): [(0.25, 30)]}
    assert price_by_exchange("Rune", Exchange(cross)) is None


def test_a_thin_book_is_read_again_in_divine_and_converted():
    books = {("rune", "exalted"): [(10, THIN_STOCK - 1)],
             ("rune", "divine"): [(3, THIN_STOCK)], ("divine", "rune"): [(0.5, 30)]}
    price = price_by_exchange("Rune", Exchange(books), divine_ex=300)
    assert (price.price_ex, price.ask_ex, price.bid_ex) == (750, 900, 600)
    assert price.quoted == "divine"
    assert price_by_exchange("Rune", Exchange(books)) is None, "no rate, no answer"


def test_a_book_just_deep_enough_is_not_read_twice():
    exchange = Exchange({("rune", "exalted"): [(10, THIN_STOCK)]})
    assert price_by_exchange("Rune", exchange, divine_ex=300).price_ex == 10
    assert ("rune", "divine") not in exchange.read


def test_divine_is_never_read_against_itself():
    exchange = Exchange({})
    assert price_by_exchange("Divine Orb", exchange, divine_ex=300) is None
    assert exchange.read == [("divine", "exalted")]


def test_the_unit_of_account_is_worth_one_without_asking():
    exchange = Exchange({})
    price = price_by_exchange("Exalted Orb", exchange)
    assert (price.price_ex, price.ask_ex, price.bid_ex) == (1, 1, 1)
    assert (price.offers, price.stock, exchange.read) == (0, 0, [])
    assert price_by_exchange("Nothing", exchange) is None


def test_fills_answer_from_exactly_their_floor():
    book = {("rune", "exalted"): [(10, 30)]}
    exchange = Exchange(book)
    price = price_by_exchange("Rune", exchange, fills={"Rune": (7, 5000)})
    assert (price.price_ex, price.quoted, price.traded_ex) == (7, "fills", 5000)
    assert (price.offers, price.stock, exchange.read) == (0, 0, [])
    assert price_by_exchange("Rune", Exchange(book), fills={"Rune": (7, 4999)}).price_ex == 10
    assert price_by_exchange("Rune", Exchange(book), fills={"Other": (7, 9999)}).price_ex == 10


def test_fills_as_old_as_the_limit_stand_aside():
    book = {("rune", "exalted"): [(10, 30)]}
    fresh = Fills(STALE_SNAPSHOT_S - 1, rune=(7, 9000))
    assert price_by_exchange("Rune", Exchange(book), fills=fresh).price_ex == 7
    stale = Fills(STALE_SNAPSHOT_S, rune=(7, 9000))
    assert price_by_exchange("Rune", Exchange(book), fills=stale).price_ex == 10


def test_the_quoted_currencies_are_repriced_and_a_refusal_keeps_the_index_rate():
    index = {"exalted": 1.0, "divine": 300.0, "chaos": 9.0, "annul": 40.0}
    books = {("divine", "exalted"): [(320, 30)], ("chaos", "exalted"): SearchDown}
    assert exchange_rates(Exchange(books), index) == {**index, "divine": 320}
    books = {("divine", "exalted"): SearchDown, ("chaos", "divine"): [(0.02, 30)]}
    assert exchange_rates(Exchange(books), index) == {**index, "chaos": pytest.approx(6)}
    assert exchange_rates(Exchange({}), index) == index, "no book, no change"
    assert index["divine"] == 300, "the index's own table is left alone"
