"""What the trade site takes in one search before it refuses it as too complex.

Every case at the edge was sent to the site on 2026-12-30: 15 passed and 16
came back "Query is too complex".
"""

from pathlib import Path

import httpx
import pytest

from sox import itemtext
from sox.cache import Cache
from sox.ggg.governor import RateGovernor
from sox.ggg.session import GGGSession, TooComplex
from sox.ggg.trade import TradeClient
from sox.valuation import candidates
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import (
    COMPLEXITY_LIMIT,
    RELAX_STEPS,
    build_query,
    complexity,
    explain_query,
)
from sox.valuation.trade_pricer import price_by_search

ITEMS = Path(__file__).parent / "fixtures" / "items"
MODS, NOTABLES = build_index(load_mods()), load_notables()


def sent(mods=0, counts=(), price=False, base=False, **groups):
    """A search with `mods` stat filters, and so many filters in each group."""
    filters = {"type_filters": {"filters": {"category": {}, "rarity": {}}}}
    filters |= {name: {"filters": {str(n): {} for n in range(size)}}
                for name, size in groups.items()}
    if price:
        filters["trade_filters"] = {"filters": {"price": {}}}
    body = {"filters": filters, "stats": [{"type": "and", "filters": [{}] * mods}]}
    body["stats"] += [{"type": "count", "filters": [{}] * size} for size in counts]
    if base:
        body["type"] = "Vile Robe"
    return {"query": body}


@pytest.mark.parametrize("taken,refused", [
    (sent(12), sent(13)),
    (sent(9, misc_filters=2), sent(10, misc_filters=2)),
    (sent(9, equipment_filters=2), sent(10, equipment_filters=2)),
    (sent(9, req_filters=2), sent(10, req_filters=2)),
    (sent(counts=(10,)), sent(counts=(11,))),
    (sent(11, price=True), sent(12, price=True)),
    (sent(11, base=True), sent(12, base=True)),
])
def test_the_cost_of_a_search_is_the_sites(taken, refused):
    assert complexity(taken) == COMPLEXITY_LIMIT
    assert complexity(refused) == COMPLEXITY_LIMIT + 1


def load(name):
    return itemtext.parse((ITEMS / f"{name}.txt").read_text())


@pytest.mark.parametrize("name", sorted(path.stem for path in ITEMS.glob("*.txt")))
def test_no_item_asks_for_more_than_the_site_takes(name):
    item = load(name)
    for step in range(len(RELAX_STEPS)):
        query = build_query(item, category_for(item) or "", MODS, NOTABLES, relax=step)
        assert complexity(query) <= COMPLEXITY_LIMIT


def test_the_weakest_mod_is_the_one_left_out():
    chest = load("SpiritLifeChest")
    lines = explain_query(chest, MODS, NOTABLES)
    assert "# to Spirit ≥ 55" in lines
    assert not any("Life Regeneration" in line for line in lines)
    left_out = dict(candidates.unsearched_rows(chest, MODS, NOTABLES))
    assert "over the filter limit" in left_out.values()


def test_spirit_on_a_chest_is_asked_for_by_the_one_id_chests_carry():
    stats = build_query(load("SpiritLifeChest"), "armour.chest", MODS, NOTABLES)["query"]["stats"]
    assert [group["type"] for group in stats] == ["and"]


def refusing(times):
    """The site, refusing the first `times` searches as too complex."""
    asked = []

    def handler(request):
        if "/search/" not in request.url.path:
            return httpx.Response(200, json={"result": [
                {"listing": {"price": {"amount": 5, "currency": "exalted"}}}] * 9})
        asked.append(request)
        if len(asked) <= times:
            return httpx.Response(400, json={"error": {
                "code": 2, "message": "Query is too complex."}})
        return httpx.Response(200, json={"id": "q", "result": list("abcdefghi"), "total": 9})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GGGSession(lambda name: RateGovernor(clock=lambda: 0.0, sleeper=lambda s: None),
                      client, "test")


def price(times, tmp_path):
    chest = load("SpiritLifeChest")
    cache = Cache(tmp_path / "c.sqlite")
    return price_by_search(chest, category_for(chest), MODS, NOTABLES,
                           TradeClient(refusing(times), cache, "L"), cache, {"exalted": 1.0})


def test_a_refused_search_asks_for_less_instead_of_ending(tmp_path):
    found = price(1, tmp_path)
    assert (found.ceiling_ex, found.searches_used) == (5, 2)


def test_only_refusals_are_an_error_and_not_an_item_above_the_market(tmp_path):
    with pytest.raises(TooComplex):
        price(9, tmp_path)
