"""Which waystones are searched for a sale price, and on what.

Measured 2026-12-26 (docs/waystones.md): a fifteen is 1 ex until one total,
or two together, nears the top of its range, and what it then asks says
nothing about its loot. Loot half again a plain stone's costs 1 ex. So a
stone worth running is searched too, and sold when it asks enough.
"""

from pathlib import Path

from sox import itemtext
from sox.valuation.query import (LOOT_WEIGHTS, RUN_LOOT, RUN_UNDER_DIV, SALE_CLIFFS, for_sale,
                                 loot_score, run_or_sell, sale_searches, sale_texts,
                                 waystone_filters, waystone_tier)

FIXTURES = Path(__file__).parent / "fixtures" / "items"


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def stone(**totals):
    """A fifteen with these totals and no others."""
    text = (FIXTURES / "JuicyMap.txt").read_text().splitlines()
    names = {"iir": "Item Rarity", "packs": "Pack Size", "rares": "Monster Rarity",
             "effect": "Monster Effectiveness", "drops": "Waystone Drop Chance"}
    given = [f"{names[key]}: +{value}% (augmented)" for key, value in totals.items()]
    at = next(i for i, line in enumerate(text) if line.startswith("Item Rarity:"))
    rest = [line for line in text if not line.startswith(tuple(names.values()))]
    return itemtext.parse("\n".join(rest[:at] + given + rest[at:]))


def test_a_stone_that_looks_good_but_is_not_is_for_sale():
    item = stone(iir=84)
    assert loot_score(item) == (59, "run it")
    assert for_sale(item) == ("Item Rarity",)
    assert sale_texts(item) == ("item rarity 84% clears 60",)


def test_a_sale_is_searched_on_every_loot_total_first():
    """Over 20 listed stones that landed within 1.1 times of their own ask;
    the total at its cliff alone sat 15 times under it. That one is asked
    second, for when nothing as good on all of them is listed."""
    item = load("SellableMap")
    every, fewer = sale_searches(item)
    assert waystone_filters(item, "map.waystone", only=every) == {
        "map_tier": {"min": 15}, "map_iir": {"min": 84}, "map_packsize": {"min": 5},
        "map_rare_monsters": {"min": 15}, "map_magic_monsters": {"min": 10}}
    assert waystone_filters(item, "map.waystone", only=fewer) == {
        "map_tier": {"min": 15}, "map_iir": {"min": 84}}
    assert waystone_filters(item, "map.waystone", only=()) == {"map_tier": {"min": 15}}


def test_two_middling_totals_are_the_second_question_when_none_is_at_its_cliff():
    """Monster rarity 43 with effectiveness 31 asked 146 ex, and either alone 1."""
    item = stone(iir=15, packs=9, rares=43, effect=31)
    assert loot_score(item)[0] >= RUN_LOOT
    assert sale_searches(item)[1] == ("Monster Rarity", "Monster Effectiveness")


def test_one_total_is_one_question():
    assert sale_searches(stone(iir=84)) == (("Item Rarity",),)


def test_drop_chance_is_asked_for_only_where_it_sells():
    assert sale_searches(stone(packs=20, drops=120))[0] == ("Pack Size", "Waystone Drop Chance")
    assert "Waystone Drop Chance" not in sale_searches(load("JuicyMap"))[0]


def test_a_stone_worth_running_is_not_for_sale_on_one_total():
    """Its price decides, not the total that clears a cliff."""
    item = load("JuicyMap")
    assert loot_score(item)[0] >= RUN_LOOT
    assert for_sale(item) == ()


def test_a_stone_worth_running_is_sold_once_it_asks_a_quarter_divine():
    item = load("JuicyMap")
    assert RUN_UNDER_DIV == 0.25
    assert run_or_sell(item, 100.0, 400.0) == "run it"
    assert run_or_sell(item, 101.0, 400.0) == "sell it"
    assert run_or_sell(item, None, 400.0) == run_or_sell(item, 101.0, None) == ""
    assert run_or_sell(stone(iir=84), 300.0, 400.0) == "", "under 70 the total says it"


def test_a_stone_under_every_cliff_is_the_books_to_price():
    for name in ("GhostExpedition", "RareMap"):
        assert for_sale(load(name)) == sale_searches(load(name)) == ()


def test_gear_is_never_for_sale_here():
    assert for_sale(load("RareItem")) == sale_searches(load("RareItem")) == ()


def test_the_cliffs_and_weights_are_the_measured_ones():
    assert SALE_CLIFFS == {"Monster Rarity": 60, "Pack Size": 35, "Item Rarity": 60,
                           "Monster Effectiveness": 45, "Waystone Drop Chance": 120}
    assert LOOT_WEIGHTS == {"Monster Rarity": 0.9, "Pack Size": 0.9,
                            "Monster Effectiveness": 0.6, "Item Rarity": 0.7}
    assert RUN_LOOT == 70


def test_the_tier_is_read_off_the_base():
    assert waystone_tier(load("SellableMap")) == 15
    assert waystone_tier(load("RareMapFakeAllProps")) == 16
    assert waystone_tier(load("RareItem")) is None
