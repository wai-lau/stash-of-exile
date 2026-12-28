"""The sums under a price: runes taken back out, loot added up, mods weighed.

Each case is built backwards from round numbers, so the expected figure can
be checked by hand.
"""

import math

import pytest

from sox.valuation.allowlists import BaseRules, ModEntry
from sox.valuation.candidates import score_rows, unsearched_rows
from sox.valuation.mods import (
    SUPPORTING_CAP,
    build_index,
    coherence_bonus,
    coherence_keys,
    explain_score,
    score_mods,
    select_synergistic,
)
from sox.valuation.damage import rune_free_aps, rune_free_dps
from sox.valuation.defences import DEFENCE_PROPERTIES, meets_without_runes, rune_free_defence
from sox.valuation.waystones import for_sale, loot_score, loot_verdict, run_or_sell, sale_searches
from sox.valuation.rolls import roll_percentiles
from sox.valuation.worth import ask_for, estimate, features, week_range


def shown(**named):
    return [{"name": name.replace("_", " "), "values": [[value, 0]]}
            for name, value in named.items()]


# --- runes come back out ---------------------------------------------------

# Physical: (80 base + 20 own + 20 rune) x (1 + 50% own + 50% rune) = 240, so
# without the rune (80 + 20) x 1.5 = 150. Fire: 20 shown, 2 of it the rune's.
# Attacks: 1.80 shown, of which a 20% rune; 1.50 without. (150 + 18) x 1.5.
WEAPON = {
    "rarity": "rare", "baseType": "Mace",
    "properties": shown(Quality="+20%", Physical_Damage="200-280", Fire_Damage="10-30",
                        Attacks_per_Second="1.80"),
    "explicitMods": ["50% increased Physical Damage", "Adds 15 to 25 Physical Damage"],
    "runeMods": ["50% increased Physical Damage", "Adds 10 to 30 Physical Damage",
                 "Adds 1 to 3 Fire Damage", "20% increased Attack Speed"],
}


def test_a_weapon_without_its_runes():
    assert rune_free_aps(WEAPON) == pytest.approx(1.5)
    assert rune_free_dps(WEAPON) == pytest.approx(252)


def test_a_weapon_that_shows_no_damage_or_no_speed_has_no_dps():
    assert rune_free_dps({"properties": shown(Attacks_per_Second="1.50")}) is None
    assert rune_free_dps({"properties": shown(Physical_Damage="10-20")}) is None
    assert rune_free_aps({"properties": shown(Attacks_per_Second="fast")}) == 0.0
    assert rune_free_aps({}) == 0.0


def test_damage_that_is_all_rune_is_no_damage():
    item = {"properties": shown(Fire_Damage="1-3", Attacks_per_Second="1.00"),
            "runeMods": ["Adds 1 to 3 Fire Damage"]}
    assert rune_free_dps(item) is None


# (60 base + 40 own + 50 rune) x (1 + 50% own + 50% rune) = 300, and
# (60 + 40) x 1.5 = 150 without the rune.
SHIELD = {
    "properties": shown(Quality="+20%", Energy_Shield="300"),
    "explicitMods": ["50% increased Energy Shield", "+40 to maximum Energy Shield"],
    "runeMods": ["50% increased Energy Shield", "+50 to maximum Energy Shield"],
}


def test_a_defence_without_its_runes():
    _, flat, percent = DEFENCE_PROPERTIES["Energy Shield"]
    assert rune_free_defence(SHIELD, "Energy Shield", flat, percent) == pytest.approx(150)
    assert rune_free_defence({}, "Energy Shield", flat, percent) is None


def test_a_listing_must_clear_every_floor_on_its_own():
    assert meets_without_runes(SHIELD, {"es": {"min": 149.9}})
    assert not meets_without_runes(SHIELD, {"es": {"min": 151}})
    assert meets_without_runes(WEAPON, {"dps": {"min": 251}})
    assert not meets_without_runes(WEAPON, {"dps": {"min": 253}})
    assert not meets_without_runes(SHIELD, {"other": {"min": 9}, "ward": None,
                                            "ev": {}, "es": {"min": 151}})


def test_a_floor_nobody_can_check_does_not_drop_the_listing():
    assert meets_without_runes(SHIELD, {"other": {"min": 9}, "ev": {"min": 5}, "es": {}})
    assert meets_without_runes({**SHIELD, "runeMods": []}, {"es": {"min": 999}}), \
        "with no rune to take off, the site's own filter has already answered"


# --- waystones -------------------------------------------------------------


@pytest.mark.parametrize("score,verdict", [
    (90, "chase"), (89, "juice it"), (70, "juice it"), (69, "run it"),
    (50, "run it"), (49, "reroll"), (0, "reroll"),
])
def test_the_loot_bands_start_at_their_floor(score, verdict):
    assert loot_verdict(score) == verdict


def stone(**totals):
    return {"baseType": "Waystone (Tier 15)", "properties": shown(**totals)}


SEVENTY = stone(Item_Rarity="+100%")                          # 0.7 x 100
SIXTY_NINE = stone(Item_Rarity="+60%", Pack_Size="+30%")      # 42 + 27


def test_a_stone_is_worth_running_from_exactly_seventy():
    assert loot_score(SEVENTY) == (70, "juice it")
    assert loot_score(SIXTY_NINE) == (69, "run it")
    assert for_sale(SEVENTY) == () and for_sale(SIXTY_NINE) == ("Item Rarity",)
    assert run_or_sell(SEVENTY, 80, 300) == "sell it"
    assert run_or_sell(SIXTY_NINE, 80, 300) == ""


def test_a_stone_of_seventy_is_searched_with_no_total_at_its_cliff():
    even = stone(Monster_Rarity="+40%", Pack_Size="+30%", Item_Rarity="+10%")
    assert loot_score(even)[0] == 70
    assert sale_searches(even)[0] == ("Item Rarity", "Pack Size", "Monster Rarity")
    under = stone(Monster_Rarity="+39%", Pack_Size="+30%", Item_Rarity="+10%")
    assert loot_score(under)[0] == 69 and sale_searches(under) == ()


def test_a_quarter_divine_exactly_is_still_run():
    assert run_or_sell(SEVENTY, 75, 300) == "run it"
    assert run_or_sell(SEVENTY, 75.1, 300) == "sell it"
    assert run_or_sell(SEVENTY, None, 300) == run_or_sell(SEVENTY, 75, None) == ""


def test_an_item_with_no_totals_has_no_loot_score():
    assert loot_score({"properties": shown(Quality="+20%")}) is None
    assert loot_score({"properties": [{"name": "Pack Size", "values": []}]}) is None


# --- mods ------------------------------------------------------------------


def mod(text, weight, category="misc", **more):
    return ModEntry(ids=[text], slug=text, text=text, weight=weight,
                    category=category, **more)


LIFE = mod("# to maximum Life", 3, "life", tags=("life",))
MANA = mod("# to maximum Mana", 2, "mana", tags=("mana",))
SMALL = [mod(f"# to {name}", 1, "attribute")
         for name in ("Strength", "Dexterity", "Intelligence")]
BLOCK = mod("# to Nothing", 0)
INDEX = build_index([LIFE, MANA, *SMALL, BLOCK])
TEXTS = ["+9 to maximum Life", "+9 to maximum Mana", "+9 to Strength", "+9 to Dexterity",
         "+9 to Intelligence", "+9 to Nothing", "unknown line"]


def test_small_mods_stop_counting_at_their_cap():
    total, by_category = score_mods(TEXTS, INDEX)
    assert SUPPORTING_CAP == 2 and total == 3 + 2 + 2
    assert by_category == {"life": 3, "mana": 2, "attribute": 2}
    assert [weight for _, weight in explain_score(TEXTS, INDEX)] == [3, 2, 1, 1, 0, 0, None]


@pytest.mark.parametrize("entry,keys", [
    (mod("a", 1, tags=("fire", "spell")), ("fire", "spell")),
    (mod("a", 1, subject="minion", minion_subtype="caster"), ("minion:caster",)),
    (mod("a", 1, subject="companion"),
     ("minion", "minion:attack", "minion:caster", "minion:companion")),
    (mod("a", 1, subject="totem", tags=("fire",)), ("totem",)),
])
def test_who_buys_a_mod(entry, keys):
    assert coherence_keys(entry) == keys


def fire(count):
    index = build_index([mod(f"# to Fire {chr(65 + n)}", 2, tags=("fire",))
                         for n in range(9)])
    return [f"+9 to Fire {chr(65 + n)}" for n in range(count)], index


@pytest.mark.parametrize("count,bonus", [
    (3, (0, "")), (4, (1, "firex4")), (5, (2, "firex5")), (6, (3, "firex6")),
    (7, (3, "firex7")),
])
def test_a_cluster_earns_from_four_mods_and_stops_at_three_points(count, bonus):
    assert coherence_bonus(*fire(count)) == bonus


def test_no_known_mod_is_no_cluster():
    assert coherence_bonus(["unknown line"], INDEX) == (0, "")
    assert select_synergistic([], 4) == ([], "")


def ranked(first, second, **details):
    """`first` must come out ahead, whichever order the two arrive in."""
    texts = {id(first): "first", id(second): "second"}
    for pair in ([first, second], [second, first]):
        assert select_synergistic(pair, 2, texts=texts, **details)[0] == [first, second]
        assert select_synergistic(pair, 1, texts=texts, **details)[0] == [first]


def test_which_mods_survive_a_narrower_search():
    heavy, light, twin = mod("a", 3), mod("b", 2), mod("c", 2)
    ranked(heavy, light)
    ranked(light, heavy, desecrated={"first"})
    ranked(light, twin, rolls={"first": (9, 0, 10), "second": (5, 0, 10)})
    ranked(light, twin, rolls={"first": (6, 0, 10)})
    ranked(light, twin, rolls={"second": (24, 20, 30)})
    ranked(light, twin, rolls={"second": (4, 0, 10), "first": (5, 5, 5)})
    ranked(light, twin, tiers={"first": 1, "second": 2})
    ranked(light, twin, tiers={"first": 9})
    ranked(heavy, light, rolls={"second": (10, 0, 10)})


# --- the rows under a score ------------------------------------------------

BASES = BaseRules(ilvl_tiers=[], slots={}, named={})


def magic(*mods):
    return {"rarity": "magic", "baseType": "Plain Ring", "itemClass": "Rings",
            "explicitMods": list(mods)}


def test_the_room_left_is_a_row_of_its_own():
    assert score_rows(magic("+9 to maximum Life"), INDEX, BASES)[-1] == ("1 open affix", 1, "")
    assert score_rows(magic(), INDEX, BASES) == []
    assert all("open" not in text for text, *_ in
               score_rows(magic("+9 to maximum Mana"), INDEX, BASES))


def test_each_row_names_the_cluster_its_mod_serves():
    texts, index = fire(4)
    rows = score_rows({**magic(*texts), "rarity": "rare"}, index, BASES)
    assert [weight for _, weight, _ in rows] == [2, 2, 2, 2]
    assert {tag for *_, tag in rows} == {"fire"}


def test_a_line_no_search_can_ask_for_is_named():
    rows = unsearched_rows(magic("unknown line"), INDEX, {})
    assert rows == [("unknown line", "unsearchable")]


# --- a structured template -------------------------------------------------


def test_a_template_of_separate_magnitudes_is_read_without_failing():
    for template in ({"mods": None}, {"mods": [{"magnitudes": None}]},
                     {"mods": [{"magnitudes": [{"min": "x", "max": 1}, {}]}]},
                     {"mods": [{"magnitudes": [{"min": 0, "max": 10}]}]}):
        assert roll_percentiles(["+9 to Strength"], {"explicit_mods": [template]}) == []


# --- the mods' own worth ---------------------------------------------------


def table(**more):
    return {"measured": "2026-01-01", "slots": {"accessory.ring": {
        "base": 0.0, "mods": {"# to maximum life": [0.0, math.log(2), 50.0]},
        "rest": {"corrupted": math.log(0.5), "ilvl": 0.0}, "miss": 3.0, "items": 9}}, **more}


def ring(life, **more):
    return {"rarity": "rare", "itemClass": "Rings", "baseType": "Ruby Ring",
            "explicitMods": [f"+{life} to maximum Life"], **more}


def test_an_estimate_multiplies_what_each_part_is_worth():
    key = next(iter(features(ring(1))[0]))
    sheet = table()
    slot = sheet["slots"]["accessory.ring"]
    slot["mods"] = {key: [0.0, math.log(2), 50.0]}
    assert estimate(ring(50), sheet).price_ex == pytest.approx(2)
    assert estimate(ring(100), sheet).price_ex == pytest.approx(4)
    assert estimate(ring(150), sheet).price_ex == pytest.approx(8)
    assert estimate(ring(400), sheet).price_ex == pytest.approx(8), "rolls stop at three"
    worth = estimate(ring(50, corrupted=True), sheet)
    assert worth.price_ex == pytest.approx(1)
    assert dict(worth.rows) == {"+50 to maximum Life": pytest.approx(2),
                                "corrupted": pytest.approx(0.5)}


def test_an_items_features_are_counted_by_kind():
    item = ring(40, fracturedMods=["+10 to Strength"], desecratedMods=["+6 to Strength", "Odd"],
                craftedMods=["x"], modTiers={"a": 1, "b": 2, "c": 1}, corrupted=True, ilvl=81)
    mods, rest = features(item)
    assert sorted(mods.values()) == [1.0, 16.0, 40.0]
    assert {k: rest[k] for k in ("fractured", "desecrated", "crafted", "tier 1", "corrupted",
                                 "ilvl", "dps", "ar", "ev", "es")} == {
        "fractured": 1, "desecrated": 2, "crafted": 1, "tier 1": 2, "corrupted": 1,
        "ilvl": 81, "dps": 0, "ar": 0, "ev": 0, "es": 0}
    bare = features({"rarity": "rare", "explicitMods": ["Adds 10 to 20 Fire Damage"]})
    assert list(bare[0].values()) == [15.0] and set(bare[1].values()) == {0.0}


def test_no_ask_for_an_item_worth_nothing():
    curve = {"sale": {"mods": {"rate": [-4.0, -0.5, -0.3], "most": 16.0, "week": [0.5, 2.0]}}}
    assert ask_for(7, 0, table=curve) is None and week_range(0, table=curve) is None
    assert ask_for(7, 0.5, table=curve) == pytest.approx(ask_for(7, 1, table=curve) / 2)
    assert week_range(1, table=curve) == (0.5, 2.0)
