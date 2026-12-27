"""What goes to the trade site and what is read back from it.

Every other test stands a fake client in for this one, so the requests
themselves had never been checked: the batch size the fetch endpoint allows,
the query id it wants, and which listings are no price at all.
"""

import json

import httpx
import pytest

from sox.cache import Cache
from sox.ggg.governor import RateGovernor
from sox.ggg.session import GGGSession
from sox.ggg.trade import FETCH_BATCH, Listing, TradeClient

LEAGUE = "Conquerors of Wraeclast"


def build(tmp_path, answer):
    """A client on a fake site, and the requests it sent."""
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, json=answer(request))

    session = GGGSession(
        lambda _name: RateGovernor(clock=lambda: 0.0, sleeper=lambda _s: None),
        httpx.Client(transport=httpx.MockTransport(handler)),
        user_agent="sox-test",
    )
    return TradeClient(session, Cache(tmp_path / "c.db"), LEAGUE), sent


def listed(amount=5, currency="divine", account="seller", **item):
    return {"listing": {"price": {"amount": amount, "currency": currency},
                        "account": {"name": account}}, "item": item}


def test_a_search_posts_the_query_to_its_own_league(tmp_path):
    query = {"query": {"status": {"option": "securable"}}}
    trade, sent = build(tmp_path, lambda _r: {
        "id": "abc", "result": ["h1", "h2"], "total": 812})
    assert trade.search(query) == ("abc", ["h1", "h2"], 812)
    assert sent[0].method == "POST"
    assert sent[0].url.path == f"/api/trade2/search/poe2/{LEAGUE}"
    assert json.loads(sent[0].content) == query


def test_a_search_without_a_total_counts_the_hashes_it_got(tmp_path):
    trade, _ = build(tmp_path, lambda _r: {"id": "abc", "result": ["h1", "h2"]})
    assert trade.search({})[2] == 2


def test_a_search_that_matches_nothing_is_empty_not_an_error(tmp_path):
    trade, _ = build(tmp_path, lambda _r: {"id": "abc", "result": [], "total": 0})
    assert trade.search({}) == ("abc", [], 0)


def test_a_fetch_never_asks_for_more_than_the_endpoint_allows(tmp_path):
    hashes = [f"h{n}" for n in range(2 * FETCH_BATCH + 3)]
    trade, sent = build(tmp_path, lambda _r: {"result": [listed()]})
    trade.fetch("abc", hashes)
    batches = [r.url.path.rsplit("/", 1)[1].split(",") for r in sent]
    assert [len(b) for b in batches] == [FETCH_BATCH, FETCH_BATCH, 3]
    assert [h for b in batches for h in b] == hashes, "a hash was dropped or asked for twice"
    assert {r.url.params["query"] for r in sent} == {"abc"}


def test_a_fetch_of_nothing_sends_nothing(tmp_path):
    trade, sent = build(tmp_path, lambda _r: {"result": []})
    assert trade.fetch("abc", []) == []
    assert sent == []


def test_a_listing_keeps_its_price_seller_and_item(tmp_path):
    trade, _ = build(tmp_path, lambda _r: {"result": [
        listed(3, "exalted", "someone", ilvl=82)]})
    assert trade.fetch("abc", ["h1"]) == [
        Listing(3.0, "exalted", "someone", {"ilvl": 82})]


@pytest.mark.parametrize("gone", [
    None,                                                   # sold since the search
    {"listing": None, "item": {}},
    {"listing": {"price": None}, "item": {}},               # no buyout
    {"listing": {"price": {"currency": "divine"}}},         # no amount
])
def test_a_listing_without_a_price_is_left_out(tmp_path, gone):
    trade, _ = build(tmp_path, lambda _r: {"result": [gone, listed(7)]})
    assert [x.amount for x in trade.fetch("abc", ["h1", "h2"])] == [7.0]


def test_a_fetch_whose_result_is_null_is_no_listings(tmp_path):
    trade, _ = build(tmp_path, lambda _r: {"result": None})
    assert trade.fetch("abc", ["h1"]) == []


def test_a_price_converts_through_the_rates_and_an_unknown_currency_does_not():
    assert Listing(2.0, "divine", "x").to_exalted({"divine": 325.0}) == 650.0
    assert Listing(2.0, "wisdom", "x").to_exalted({"divine": 325.0}) is None


@pytest.mark.parametrize("name", ["stats", "filters"])
def test_the_data_tables_are_asked_for_once(tmp_path, name):
    trade, sent = build(tmp_path, lambda r: {"from": r.url.path})
    first, second = getattr(trade, name)(), getattr(trade, name)()
    assert first == second == {"from": f"/api/trade2/data/{name}"}
    assert len(sent) == 1
