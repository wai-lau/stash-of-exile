"""What the trade site is actually asked, filter by filter.

A wrong filter does not fail. It answers a different question: an id from the
wrong table matches nothing, a total counted twice asks for twice the item, a
minimum of nothing is refused, and each of those spends a search. The mods here
are made up, so every expected query can be read off the test.
"""

import pytest

from sox.valuation.allowlists import ModEntry, load_flags, load_skills
from sox.valuation.mods import build_index
from sox.valuation.categories import category_for
from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum, rune_free_defence
from sox.valuation.pseudo import pseudo_totals
from sox.valuation.query import build_query, query_hash
from sox.valuation.stat_filters import (
    filter_value,
    flag_stat_ids,
    granted_skill_filter,
    stat_ids_for,
)
from sox.valuation.waystones import waystone_filters


def mod(text, weight=1, ids=None, **more):
    name = text.replace("#", "").replace("%", "").strip().replace(" ", "_").lower()
    return ModEntry(ids=ids or [f"explicit.{name}"], slug=name, text=text,
                    weight=weight, category="misc", **more)


def shown(**named):
    return [{"name": name.replace("_", " "), "values": [[value, 0]]}
            for name, value in named.items()]


def ring(*mods, **more):
    return {"rarity": "rare", "itemClass": "Rings", "baseType": "Iron Ring",
            "explicitMods": list(mods), **more}


def query(item, *entries, relax=0, notables=None):
    return build_query(item, category_for(item), build_index(list(entries)),
                       notables or {}, relax=relax)["query"]


def asked(item, *entries, **more):
    """The stat filters of the `and` group, as (id, minimum)."""
    return [(f["id"], f["value"].get("min"))
            for f in query(item, *entries, **more)["stats"][0]["filters"]]


# --- defences --------------------------------------------------------------

ES = DEFENCE_PROPERTIES["Energy Shield"]


@pytest.mark.parametrize("quality,floor", [
    (None, 120), ("+0%", 120), ("+20%", 100), ("+50%", 80), ("odd", 120),
])
def test_a_defence_is_asked_for_as_the_site_files_it(quality, floor):
    """The site files every defence at 20% quality, and no quality is none."""
    lines = {"Energy_Shield": "100", **({"Quality": quality} if quality else {})}
    chest = {"rarity": "rare", "itemClass": "Body Armours", "properties": shown(**lines)}
    assert query(chest)["filters"]["equipment_filters"]["filters"] == {"es": {"min": floor}}


@pytest.mark.parametrize("ranged", [True, False])
def test_a_rune_leaves_the_floor_whether_or_not_it_states_a_range(ranged):
    """(60 + 40 own + 50 rune) x (1 + 52% own + 48% rune) = 300 shown; at its
    lowest rolls and without the runes, (60 + 30) x 1.4 = 126."""
    own = {"52% increased Energy Shield": (52, 40, 60),
           "+40 to maximum Energy Shield": (40, 30, 50)}
    runes = {"48% increased Energy Shield": (48, 48, 48),
             "+50 to maximum Energy Shield": (50, 50, 50)}
    item = {"rarity": "rare", "properties": shown(Quality="+20%", Energy_Shield="300"),
            "explicitMods": list(own), "runeMods": [*runes, "Bonded: a line with no number"],
            "modRanges": {**own, **runes} if ranged else own}
    assert equipment_minimum(item, "Energy Shield", *ES[1:]) == 126
    assert equipment_minimum({**item, "rarity": "unique"}, "Energy Shield", *ES[1:]) == 152


def test_a_listings_other_percentages_do_not_touch_its_defence():
    item = {"properties": shown(Quality="+20%", Energy_Shield="300"),
            "explicitMods": ["+50% to Fire Resistance", "50% increased Energy Shield"],
            "runeMods": ["100% increased Energy Shield"]}
    assert rune_free_defence(item, "Energy Shield", *ES[1:]) == pytest.approx(180)


def test_a_property_line_with_nothing_on_it_is_no_property():
    bare = [{"name": name, "values": []} for name in ("Quality", "Sockets", "Energy Shield")]
    chest = {"rarity": "rare", "itemClass": "Body Armours", "properties": bare}
    assert "equipment_filters" not in query(chest)["filters"]
    assert rune_free_defence(chest, "Energy Shield", *ES[1:]) is None


def test_a_defence_floor_is_never_nothing():
    item = {"rarity": "rare", "properties": shown(Energy_Shield="0")}
    assert equipment_minimum(item, "Energy Shield", *ES[1:]) == 1
    assert equipment_minimum({"rarity": "rare"}, "Energy Shield", *ES[1:]) is None


def test_a_listing_whose_defence_is_all_rune_has_none_left():
    item = {"properties": shown(Quality="+20%", Energy_Shield="30"),
            "explicitMods": ["a line about nothing", "+5% to Fire Resistance"],
            "runeMods": ["+50 to maximum Energy Shield"]}
    assert rune_free_defence(item, "Energy Shield", *ES[1:]) == 0


# --- ids and values --------------------------------------------------------


def test_a_local_mod_is_asked_for_by_its_local_id_only_where_it_is_local():
    weapons = mod("# to Accuracy", ids=["explicit.worn"],
                  local_ids=("explicit.stat_691932474",))
    armours = mod("# to Armour", ids=["explicit.worn"], local_ids=("explicit.own",))
    for category, accuracy, armour in [
            ("weapon.bow", "explicit.stat_691932474", "explicit.worn"),
            ("armour.gloves", "explicit.worn", "explicit.own"),
            ("armour.quiver", "explicit.worn", "explicit.worn"),
            ("accessory.ring", "explicit.worn", "explicit.worn")]:
        assert stat_ids_for(weapons, category) == (accuracy,)
        assert stat_ids_for(armours, category) == (armour,)
    assert stat_ids_for(mod("# to X", ids=["explicit.x"]), "weapon.bow") == ("explicit.x",)


def test_a_mod_is_compared_by_the_average_of_its_numbers():
    """Sceptres and thorns too: "1 to 26" is filed as 13.5, and was asked as 1."""
    assert filter_value("Allies in your Presence deal # to # added Damage", [1, 26]) == 13.5
    assert filter_value("# to # Physical Thorns damage", [45, 75]) == 60
    assert filter_value("Adds # to # Fire Damage", [10, 20]) == 15
    assert filter_value("gain # Cold Surge or # Fire Surge", [4, 6]) == 5
    assert filter_value("Has # to # Physical damage, # to # per Boss's Face Broken",
                        [8, 12, 3, 4]) == 6.75
    assert filter_value("Adds # to # Fire Damage", [10]) == 10


def test_a_number_the_wording_fixes_is_no_roll():
    """At 10 or more, "Every 10 seconds" matched none of 9,851 listings."""
    shrine = mod("Every 10 seconds, gain a Shrine buff", ids=["explicit.shrine"])
    assert asked(ring("Every 10 seconds, gain a Shrine buff"), shrine) == [
        ("explicit.shrine", None)]
    late = mod("Every 4 seconds, Recover # Life", ids=["explicit.late"])
    line = "Every 4 seconds, Recover 90 Life"
    assert asked(ring(line, modRanges={line: (90, 80, 95)}), late) == [("explicit.late", 80)]


def test_less_of_a_cost_is_asked_for_as_a_minus_and_a_drawback_is_not():
    """The site files "9% reduced" as -9 of an increase."""
    prices = mod("#% increased Merchant Prices", ids=["explicit.prices"])
    line = "9% reduced Merchant Prices"
    stats = query(ring(line, modRanges={line: (9, 8, 10)}), prices)["stats"]
    assert stats[0]["filters"] == [{"id": "explicit.prices", "value": {"max": -8}}]
    # The game prints such a range from its best end.
    line = "48% reduced Duration of Bleeding on You"
    bleed = mod("#% increased Duration of Bleeding on You", ids=["explicit.bleed"])
    stats = query(ring(line, modRanges={line: (48, 50, 46)}), bleed)["stats"]
    assert stats[0]["filters"] == [{"id": "explicit.bleed", "value": {"max": -46}}]
    speed = mod("#% increased Attack Speed", ids=["explicit.speed"])
    assert asked(ring("9% reduced Attack Speed"), speed) == []


def test_a_mod_known_under_two_ids_is_asked_for_under_either():
    spirit = mod("# to Spirit", ids=["explicit.a", "explicit.b"])
    stats = query(ring("+30 to Spirit"), spirit)["stats"]
    assert stats == [
        {"type": "and", "filters": []},
        {"type": "count", "value": {"min": 1}, "filters": [
            {"id": "explicit.a", "value": {"min": 30}},
            {"id": "explicit.b", "value": {"min": 30}}]}]


def test_each_source_of_a_mod_is_asked_for_in_its_own_table():
    speed = mod("#% increased Haste", ids=["explicit.stat_1"],
                implicit_ids=("implicit.stat_2",))
    plain = mod("#% increased Reach", ids=["explicit.stat_3"])
    line, reach = "9% increased Haste", "9% increased Reach"
    assert asked(ring(line), speed) == [("explicit.stat_1", 9)]
    assert asked(ring(enchantMods=[line]), speed) == [("enchant.stat_1", 9)]
    assert asked(ring(implicitMods=[line], modRanges={line: (9, 5, 12)}), speed) \
        == [("implicit.stat_2", 5)]
    assert asked(ring(implicitMods=[reach]), plain) == [], \
        "with no implicit id there is nothing to ask"


def test_a_mod_without_a_number_is_asked_for_by_its_id_alone():
    """Boots Immune to Chill were priced as boots without it, from 17 where
    the ones that have it ask 255."""
    haste, reach = mod("#% increased Haste", ids=["explicit.stat_1"]), mod("Has Reach")
    assert asked(ring("9% increased Haste", "Has Reach"), haste, reach) == [
        ("explicit.stat_1", 9), ("explicit.has_reach", None)]


def test_a_line_the_table_cannot_place_is_left_out():
    assert asked(ring("Has Reach", "Allocates Nowhere")) == []
    assert asked(ring("Allocates Somewhere"), notables={"Somewhere": ("explicit.n",)}) \
        == [("explicit.n", None)]


def test_two_mods_that_share_a_wording_are_both_asked_for():
    """Two passives are called Devastation, and an item says only the name."""
    one_of = {"type": "count", "value": {"min": 1}, "filters": [
        {"id": "explicit.a", "value": {}}, {"id": "explicit.b", "value": {}}]}
    twins = {"Somewhere": ("explicit.a", "explicit.b")}
    assert one_of in query(ring("Allocates Somewhere"), notables=twins)["stats"]
    text, ids = next((t, i) for t, i in load_flags()["explicit"].items()
                     if len(i) > 1 and not t.startswith("Allocates "))
    groups = query(ring(text, rarity="unique"))["stats"]
    assert [f["id"] for g in groups if g["type"] == "count" for f in g["filters"]] == list(ids)


# --- totals ----------------------------------------------------------------


@pytest.mark.parametrize("line,totals", [
    ("+10 to maximum Life", {"life": 10}),
    ("+10 to maximum Mana", {"mana": 10}),
    ("+10% to Fire Resistance", {"elemental_resistance": 10}),
    ("+10% to all Elemental Resistances", {"elemental_resistance": 30}),
    ("+10% to Chaos Resistance", {"chaos_resistance": 10}),
    ("+1% to Chaos Resistance", {"chaos_resistance": 1}),
    ("+10 to Strength", {"strength": 10}),
    ("+10 to Dexterity", {"dexterity": 10}),
    ("+10 to Intelligence", {"intelligence": 10}),
    ("+10 to all Attributes", {"strength": 10, "dexterity": 10, "intelligence": 10}),
    ("Minions have +10% to Fire Resistance", {}),
])
def test_what_a_line_adds_to_each_total(line, totals):
    assert {pid: value for pid, value, _ in pseudo_totals(ring(line))} == {
        f"pseudo.pseudo_total_{name}": value for name, value in totals.items()}


LIFE, MANA = "+10 to maximum Life", "+10 to maximum Mana"
FIRE, COLD, BOLT = (f"+10% to {e} Resistance" for e in ("Fire", "Cold", "Lightning"))


def totals_in_order(*lines, index=None):
    return [pid.removeprefix("pseudo.pseudo_total_")
            for pid, *_ in pseudo_totals(ring(*lines), index)]


def test_totals_rank_by_their_heaviest_mod_and_then_by_how_many_feed_them():
    assert totals_in_order(LIFE, FIRE, COLD) == ["elemental_resistance", "life"]
    heavy = build_index([mod("# to maximum Mana", 3), mod("#% to Fire Resistance", 1)])
    assert totals_in_order(LIFE, MANA, FIRE, COLD, index=heavy) == [
        "mana", "elemental_resistance", "life"]


# --- what survives a wider search ------------------------------------------

THREE, TWO, ONE = mod("# to Three", 3), mod("# to Two", 2), mod("# to One", 1)
RES = [mod(f"#% to {e} Resistance", 1) for e in ("Fire", "Cold", "Lightning")]
LINES = ["+3 to Three", "+3 to Two", "+3 to One"]
TOTAL = "pseudo.pseudo_total_elemental_resistance"


def ladder(item, *entries, relax=0):
    return [i.removeprefix("explicit.to_").removeprefix("pseudo.pseudo_total_")
            for i, _ in asked(item, *entries, relax=relax)]


def test_without_a_cluster_a_total_goes_in_by_weight():
    item = ring(*LINES, FIRE, COLD)
    assert ladder(item, THREE, TWO, ONE, *RES) == [
        "three", "two", "elemental_resistance", "one"]


def test_three_rolls_feeding_a_total_raise_it_a_rank():
    item = ring(*LINES, FIRE, COLD, BOLT)
    assert ladder(item, THREE, TWO, ONE, *RES) == [
        "three", "elemental_resistance", "two", "one"]
    assert ladder(item, THREE, TWO, ONE, *RES, relax=3) == ["three", "elemental_resistance"]


def test_a_desecrated_mod_stays_ahead_of_a_heavier_total():
    item = ring("+3 to Two", FIRE, COLD, BOLT, desecratedMods=["+3 to One"])
    assert ladder(item, TWO, ONE, *RES) == ["one", "elemental_resistance", "two"]


def test_totals_of_one_weight_keep_their_order():
    item = ring(FIRE, COLD, LIFE, "+3 to One")
    entries = (*RES, mod("# to maximum Life", 1), ONE)
    assert ladder(item, *entries) == ["elemental_resistance", "life", "one"]


def test_a_total_no_listed_mod_feeds_goes_last():
    assert ladder(ring(FIRE, "+3 to One"), ONE) == ["one", "elemental_resistance"]


def test_with_a_cluster_its_mods_lead_and_each_filter_is_sent_once():
    flame = [mod(f"# to Flame {n}", 2, tags=("fire",)) for n in ("A", "B")]
    item = ring("+3 to Flame A", "+3 to Flame B", "+3 to Three", LIFE, "+3 to Intelligence",
                "+3 to Dexterity")
    entries = (*flame, THREE, mod("# to maximum Life", 1, tags=("defence",)),
               mod("# to Intelligence", 1, tags=("fire",)))
    assert ladder(item, *entries) == [
        "intelligence", "flame_a", "flame_b", "life", "three", "dexterity"]


def test_of_two_equal_mods_the_better_roll_and_then_the_better_tier_survives():
    a, b = mod("# to Alpha", 2), mod("# to Beta", 2)
    lines = "+3 to Alpha", "+9 to Beta"
    rolls = {"+3 to Alpha": (3, 0, 10), "+9 to Beta": (9, 0, 10)}
    assert ladder(ring(*lines, modRanges=rolls), a, b, relax=4) == ["beta"]
    tiers = {"+3 to Alpha": 4, "+9 to Beta": 1}
    assert ladder(ring(*lines, modTiers=tiers), a, b, relax=4) == ["beta"]


# --- what the item is ------------------------------------------------------


def test_only_a_unique_is_asked_for_by_name_and_only_a_base_that_is_known():
    rare = query(ring(name="Doom Knuckle"))
    assert "name" not in rare and "type" not in rare
    unique = query({**ring(name="Doom Knuckle"), "rarity": "unique"})
    assert (unique["name"], unique["type"]) == ("Doom Knuckle", "Iron Ring")
    odd = query({**ring(), "rarity": "magic", "baseType": "No Such Base"})
    assert "type" not in odd


def test_one_question_has_one_hash_however_it_is_written_down():
    """The hash is what finds an answer already paid for."""
    assert query_hash({"a": 1, "b": 2}) == query_hash({"b": 2, "a": 1})
    assert query_hash({"a": 1}) != query_hash({"a": 2})


def test_a_family_is_read_off_the_class_or_the_base():
    assert category_for({"itemClass": "Inscribed Ultimatum"}) == "map.ultimatum"
    assert category_for({"baseType": "Precursor Tablet"}) == "map.tablet"
    assert category_for({"itemClass": "Hideout Doodads"}) is None


def test_a_tier_is_asked_for_only_when_there_is_one():
    stone = {"baseType": "Waystone (Tier 15)",
             "properties": shown(Pack_Size="+1%", Item_Rarity="+0%")}
    assert waystone_filters(stone, "map.waystone") == {
        "map_tier": {"min": 15}, "map_packsize": {"min": 1}}
    assert waystone_filters({"baseType": "Precursor Tablet"}, "map.tablet") == {}
    assert waystone_filters(stone, "accessory.ring") == {}


def test_a_gem_is_asked_for_by_the_level_and_quality_it_has():
    gem = {"rarity": "gem", "itemClass": "Skill Gems", "baseType": "Spark"}
    bare = query(gem)["filters"]
    assert "quality" not in bare["type_filters"]["filters"]
    assert "gem_level" not in bare["misc_filters"]["filters"]
    full = query({**gem, "properties": shown(Level="19", Quality="+7%")})["filters"]
    assert full["type_filters"]["filters"]["quality"] == {"min": 7}
    assert full["misc_filters"]["filters"]["gem_level"] == {"min": 19}


def test_a_line_without_a_number_identifies_a_unique_and_never_a_rare():
    text, stat_id = next((t, i) for t, i in load_flags()["explicit"].items()
                         if not any(c.isdigit() for c in t))
    assert flag_stat_ids({"rarity": "unique"}, text) == stat_id
    assert flag_stat_ids({"rarity": "rare"}, text) is None
    assert flag_stat_ids({"rarity": "unique"}, "+5 to Strength") is None


def grants(line):
    return {"properties": shown(**{"Grants_Skill": line})}


def test_a_granted_skill_is_asked_for_only_when_it_is_known():
    skills = load_skills()
    one = next(name for name, ids in skills.items() if len(ids) == 1)
    two = next(name for name, ids in skills.items() if len(ids) == 2)
    assert granted_skill_filter(grants(f"Level 7 {one}")) == {
        "id": skills[one][0], "value": {"min": 7}}
    either = granted_skill_filter(grants(f"Level 7 {two}"))
    assert either["value"] == {"min": 1} and len(either["filters"]) == 2
    assert granted_skill_filter(grants("Level 7 No Such Skill")) is None
    assert granted_skill_filter(grants("Raise Shield")) is None
    assert granted_skill_filter({"properties": [{"name": "Grants Skill", "values": []}]}) is None
