"""Which id a mod is searched under, and the number it is asked at."""

from pathlib import Path

import pytest

from sox import itemtext
from sox.valuation.allowlists import load_bases, load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import build_query
from sox.valuation.stat_filters import stat_ids_for

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()

GALE_NAIL = """Item Class: Rings
Rarity: Rare
Gale Nail
Sapphire Ring
--------
Requirements:
Level: 60
--------
Item Level: 81
--------
+28% to Cold Resistance (implicit)
--------
{ Prefix Modifier "Flaming" (Tier: 3) }
29(26-30)% increased Fire Damage
{ Prefix Modifier "Catalyzing" (Tier: 3) }
27(26-30)% increased Chaos Damage
{ Suffix Modifier "of Legerdemain" (Tier: 4) }
24(20-25)% increased Cast Speed
{ Suffix Modifier "of the Lamprey" (Tier: 2) }
Leech 7.81(7-8)% of Physical Attack Damage as Life
"""

ERIANS_COBBLE = """Item Class: Helmets
Rarity: Unique
Erian's Cobble
Guarded Helm
--------
Item Level: 80
--------
+8(0-10) to Strength
+3(0-10) to Dexterity
+24(0-30) to maximum Life
"""

ITEM = itemtext.parse(
    (Path(__file__).parent / "fixtures" / "items" / "RareItem.txt").read_text()
)


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _warden_text():
    return Path("tests/fixtures/items/ForgottenWardenTwiceCorrupted.txt").read_text()


def test_never_searched_on_an_unrevealed_mod():
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    item = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nDoom Guardian\nVaal Cuirass\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+96 to maximum Life\n"
        "{ Desecrated Prefix Modifier }\nUnrevealed Prefix Modifier\n"
    )
    query = build_query(item, category_for(item), MODS, NOTABLES)
    dumped = str(query)
    assert "Unrevealed" not in dumped


def test_a_corruption_enhancement_is_an_enchant_not_an_explicit():
    """It occupies no affix slot, and the trade API files it under the enchant
    group — the same place the notables turned out to live.

    Searched as explicit it returned 0 listings live where the enchant group
    returned thousands, so the mod silently contributed nothing.
    """
    from sox.valuation.stat_filters import regroup

    item = itemtext.parse(_warden_text())
    assert item["enchantMods"] == ["40% increased Thorns damage"]
    assert "40% increased Thorns damage" not in item["explicitMods"]
    assert regroup(("explicit.stat_1315743832",), "enchant") == (
        "enchant.stat_1315743832",
    )


def test_an_implicit_is_searched_under_the_implicit_group():
    """An implicit is a real stat a buyer filters on, but the trade API files
    it under its own group.

    `implicit.stat_3299347043` and `explicit.stat_3299347043` are the same
    stat reached two ways, and asking the explicit table about an implicit
    returns nothing — so this used to be dropped from the search entirely.
    """
    # Rarity has no pseudo total, so it reaches the query as itself. A
    # resistance implicit would be folded into the pseudo instead, which is
    # group-independent and needs no twin.
    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nX\nGold Amulet\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Implicit Modifier }\n18(15-20)% increased Rarity of Items found\n"
        "--------\n"
        "{ Prefix Modifier }\n+96(90-99) to maximum Life\n"
    )
    assert item["implicitMods"] == ["18% increased Rarity of Items found"]

    ids = [f["id"] for g in build_query(item, category_for(item), MODS, NOTABLES)[
        "query"]["stats"] for f in g["filters"]]
    assert "implicit.stat_3917489142" in ids, "the implicit reached the query"
    assert not any(i.startswith("explicit.stat_3917489142") for i in ids), \
        "and not under the explicit group, which would match nothing"


def test_the_allowlisted_mods_with_an_implicit_twin_are_exactly_known():
    """The map has to be exact: only 178 of the 3031 explicit stats have an
    implicit twin, so an unchecked prefix swap would send filters that match
    no listing. Forty, and flat Energy Shield since a Lunar Amulet's implicit
    went unsearched."""
    from sox.valuation.allowlists import load_mods

    with_twin = [m for m in load_mods() if m.implicit_ids]
    assert len(with_twin) == 44
    for entry in with_twin:
        assert all(i.startswith("implicit.") for i in entry.implicit_ids)
        # Same numeric stat, different table.
        assert {i.split(".", 1)[-1] for i in entry.implicit_ids} <= {
            i.split(".", 1)[-1] for i in entry.ids}


def test_an_implicit_scores_nothing_and_costs_no_affix_slot():
    """It is searched, not scored: an implicit does not occupy a prefix or
    suffix, so it must not eat into the room left to craft either."""
    from sox.valuation.candidates import score_rows, used_affixes

    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nX\nGold Amulet\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Implicit Modifier }\n18(15-20)% increased Rarity of Items found\n"
        "--------\n"
        "{ Prefix Modifier }\n+96(90-99) to maximum Life\n"
    )
    assert used_affixes(item) == 1, "the implicit is not an affix"
    rows = score_rows(item, MODS, load_bases())
    implicit_rows = [r for r in rows if r[2] == "implicit"]
    assert implicit_rows == [("18% increased Rarity of Items found", None, "implicit")]


def test_an_implicit_is_filtered_at_the_floor_of_its_range():
    """An implicit comes with the base rather than being rolled onto it.

    The buyer is shopping for the base and will take any roll of it, so
    filtering at ours would drop the same base over a difference nobody is
    paying for.
    """
    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nX\nGold Amulet\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Implicit Modifier }\n18(15-20)% increased Rarity of Items found\n"
        "--------\n"
        "{ Prefix Modifier }\n+96(90-99) to maximum Life\n"
    )
    filters = {f["id"]: f["value"]["min"] for g in
               build_query(item, category_for(item), MODS, NOTABLES)["query"]["stats"]
               for f in g["filters"]}
    assert filters["implicit.stat_3917489142"] == 15.0, "the floor, not our 18"
    # An explicit is still filtered at what we actually rolled.
    assert filters["pseudo.pseudo_total_life"] == 90


def test_an_explicit_is_searched_at_its_roll_range_floor():
    """Gale Nail, live: five minimums at the exact rolls matched 0 listings.
    Every same-tier near-copy rolled a point under on some axis — fire 28
    against 29, leech 7.76 against 7.81 — and the ladder, able only to drop
    whole mods, priced the ring at the 1 ex junk floor while the same-tier
    market sat at 3-20 ex. A roll one point lower is the same good at the
    same tier, so the floor of the roll's own range is the honest minimum,
    exactly as implicits already search."""
    item = itemtext.parse(GALE_NAIL)
    query = build_query(item, category_for(item), MODS, NOTABLES)
    mins = {f["id"]: f["value"]["min"]
            for f in query["query"]["stats"][0]["filters"] if "id" in f}
    assert mins["explicit.stat_3962278098"] == 26   # fire, rolled 29
    assert mins["explicit.stat_2891184298"] == 20   # cast speed, rolled 24
    assert mins["explicit.stat_2557965901"] == 7    # leech, rolled 7.81


def test_an_added_damage_mod_keeps_its_average_minimum():
    """The trade filter for "Adds # to #" compares the AVERAGE of the two
    numbers, and modRanges holds one roll's range — not the average's — so
    flooring it would compare the wrong quantity. 12 to 31 averages 21.5."""
    item = load("RingImplicitTwin")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    mins = [f["value"]["min"] for group in query["query"]["stats"]
            for f in group["filters"] if "id" in f]
    assert 21.5 in mins


def test_a_uniques_mods_are_searched_at_their_roll_not_the_range_floor():
    """Every Erian's Cobble mod rolls from 0, so its range floor asks for any
    copy at all: 112 listings at 1 ex, and the roll that escalated it never
    in the query. On a unique the roll is the only thing separating copies —
    the defences already search that way. The tier-floor argument is a
    rare's: there is no same-tier near-copy of a unique, only a worse one."""
    item = itemtext.parse(ERIANS_COBBLE)
    query = build_query(item, category_for(item), MODS, NOTABLES)
    mins = {f["id"]: f["value"]["min"]
            for f in query["query"]["stats"][0]["filters"] if "id" in f}
    assert mins["explicit.stat_4080418644"] == 8    # strength, range 0-10
    assert mins["explicit.stat_3299347043"] == 24   # life, range 0-30


def test_minimums_are_never_lowered():
    """Searching below your own values prices a WORSE item, not yours."""
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    def minimums(relax):
        q = build_query(ITEM, category_for(ITEM), MODS, NOTABLES, relax=relax)
        return {f["id"]: f["value"].get("min") for f in q["query"]["stats"][0]["filters"]}

    strict = minimums(0)
    for rung in range(1, 4):
        widened = minimums(rung)
        # Fewer stats each rung, but every surviving minimum is unchanged.
        assert len(widened) <= len(strict)
        for stat_id, value in widened.items():
            assert value == strict[stat_id], f"rung {rung} lowered {stat_id}"


def test_added_damage_filters_on_the_average():
    """The API compares the average of "Adds X to Y", not the low roll.

    Verified live: cold min=121 (the low) returns 29 results while min=152
    (the average) returns 8. Passing the low asks for items at least as good
    as the BOTTOM of the range, which is a different question.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query
    from sox.valuation.stat_filters import filter_value

    assert filter_value("Adds # to # Cold Damage", [121.0, 183.0]) == 152.0
    assert filter_value("# to maximum Life", [96.0]) == 96.0

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\nAdds 121 to 183 Cold Damage\n"
    )
    query = build_query(item, category_for(item), MODS, NOTABLES)
    mins = [f["value"]["min"] for f in query["query"]["stats"][0]["filters"]]
    assert 152.0 in mins


def test_desecrated_mods_reach_the_query():
    """A revealed desecrated roll is often the strongest mod on the item.

    It was counted by the score and then never searched on, which valued a
    1-divine quarterstaff at 3 exalted.
    """
    from sox.valuation.query import searched_item_texts
    from sox.valuation.stat_filters import searchable_mods

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "Adds 121(115-125) to 183(175-190) Cold Damage\n"
        "--------\n98(78-118)% increased Cold Damage (desecrated)\n"
    )
    assert "98% increased Cold Damage" in searchable_mods(item)
    assert "98% increased Cold Damage" in searched_item_texts(item, MODS, NOTABLES)


def test_rune_mods_are_neither_scored_nor_searched():
    from sox.valuation.candidates import item_mods
    from sox.valuation.stat_filters import searchable_mods

    item = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nX\nVaal Cuirass\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+96 to maximum Life\n"
        "--------\n36% increased Physical Damage (rune)\n"
    )
    assert "36% increased Physical Damage" not in item_mods(item)
    assert "36% increased Physical Damage" not in searchable_mods(item)


@pytest.mark.parametrize("text, weapon, elsewhere", [
    ("#% increased Critical Hit Chance", "explicit.stat_2375316951", "explicit.stat_587431675"),
    ("#% increased Attack Speed", "explicit.stat_210067635", "explicit.stat_681332047"),
    ("# to Accuracy Rating", "explicit.stat_691932474", "explicit.stat_803737631"),
])
def test_only_a_weapon_carries_these_as_its_own(text, weapon, elsewhere):
    """Read off 18,697 listings on 2027-01-01. Under the other id a search finds
    no weapon with crit, and no gloves or quiver with attack speed."""
    entry = MODS[text.lower()]
    for category in ("weapon.dagger", "weapon.bow"):
        assert stat_ids_for(entry, category) == (weapon,)
    for category in ("armour.gloves", "armour.quiver", "armour.helmet", "accessory.ring",
                     "jewel"):
        assert stat_ids_for(entry, category) == (elsewhere,)


def test_mana_on_kill_is_asked_for_under_the_id_listings_have():
    entry = MODS["recover #% of maximum mana on kill"]
    for category in ("jewel", "accessory.ring"):
        assert stat_ids_for(entry, category) == ("explicit.stat_1604736568",)


@pytest.mark.parametrize("rarity, floor", [("rare", 25 + 3 + 10), ("unique", 30 + 5 + 10)])
def test_movement_speed_is_asked_for_as_the_total_the_site_counts(rarity, floor):
    """From an affix, a corruption and the base at once: of 911 boots with 30%
    and 5% more from a corruption, all 911 passed 35% (live, 2027-01-01)."""
    affix, corruption, base = (f"{n}% increased Movement Speed" for n in (30, 5, 10))
    boots = {"rarity": rarity, "itemClass": "Boots", "name": "x", "baseType": "y",
             "explicitMods": [affix], "enchantMods": [corruption], "implicitMods": [base],
             "modRanges": {affix: (30, 25, 30), corruption: (5, 3, 5)}}
    speed = "pseudo.pseudo_increased_movement_speed"

    def asked(item):
        return [f for g in build_query(item, "armour.boots", MODS, {})["query"]["stats"]
                for f in g["filters"] if f["id"] == speed]
    assert asked(boots) == [{"id": speed, "value": {"min": floor}}]
    assert asked(boots | {"explicitMods": [], "enchantMods": []}) == [], "it is the base's"
