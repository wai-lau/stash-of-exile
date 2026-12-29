"""A relic's mods, and a trial key's level: both went out as "any relic", "any key"."""

import pytest

from sox import itemtext
from sox.valuation.categories import category_for
from sox.valuation.query import build_query, explain_query
from test_unlisted_mods import INDEX

RELIC = """Item Class: Relics
Rarity: Magic
Hasted Urn Relic of Merit
--------
Item Level: 81
--------
{ Prefix Modifier "Hasted" (Tier: 1) }
10(7-10)% increased Movement Speed
{ Suffix Modifier "of Merit" (Tier: 1) }
+39(36-40)% to Honour Resistance
"""


def search(text):
    item = itemtext.parse(text)
    return item, build_query(item, category_for(item), INDEX, {})["query"]


def test_a_relic_is_searched_on_its_own_mods():
    """Movement speed on a relic is another stat than on boots, and no total."""
    item, query = search(RELIC)
    assert query["type"] == "Urn Relic"
    assert {f["id"]: f["value"] for f in query["stats"][0]["filters"]} == {
        "sanctum.stat_1416455556": {"min": 7}, "sanctum.stat_2287831219": {"min": 36}}
    assert "#% to Honour Resistance ≥ 36" in explain_query(item, INDEX, {})


def test_a_prosperos_coin_is_searched_as_the_accessory_the_site_files_it_under():
    item, query = search(
        "Item Class: Coins\nRarity: Magic\nProspero's Coin - Sanguine Tides\n--------\n"
        "Item Level: 68\n--------\n64(50-80)% increased amount of Life Leeched\n--------\n"
        "Corrupted\n")
    assert category_for(item) == "accessory" and query["type"] == "Prospero's Coin"
    assert query["stats"][0]["filters"]


def test_a_relics_stat_is_asked_of_nothing_else():
    boots = RELIC.replace("Relics", "Boots").replace("Urn Relic", "Rawhide Boots")
    _item, query = search(boots)
    assert not any(f["id"].startswith("sanctum") for f in query["stats"][0]["filters"])


@pytest.mark.parametrize("item_class,base,level", [
    ("Trial Coins", "Djinn Barya", 75), ("Inscribed Ultimatum", "Inscribed Ultimatum", 80)])
def test_a_trial_key_is_searched_at_its_area_level(item_class, base, level):
    item, query = search(f"Item Class: {item_class}\nRarity: Currency\n{base}\n--------\n"
                         f"Area Level: {level}\nNumber of Trials: 4\n--------\n"
                         f"Item Level: {level}\n")
    assert query["filters"]["misc_filters"]["filters"]["area_level"] == {"min": level}
    assert query["type"] == base
    assert f"area level ≥ {level}" in explain_query(item, INDEX, {})
