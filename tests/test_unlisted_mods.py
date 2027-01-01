"""Every mod GGG's table knows is searchable, allowlisted or not.

Glyph Beads, live: "37% increased Evasion Rating" and "24% increased Global
Armour, Evasion and Energy Shield" on a rare amulet printed as
(unsearchable) — neither is in the allowlist, so neither had a stat id —
and the first rung searched an item two mods short of the one in hand.
The allowlist decides WEIGHT; the trade stats table decides what can be
searched at all.
"""

import gzip
import json
from pathlib import Path

import pytest

from sox import itemtext
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.candidates import item_mods, unsearched_rows
from sox.valuation.mods import (
    build_index,
    countless,
    match_mod,
    normalize_mod,
    score_mods,
    unlisted_mods,
)
from sox.valuation.categories import category_for
from sox.valuation.query import build_query, explain_query
from sox.valuation.stat_filters import stat_ids_for

STATS = json.load(gzip.open(
    Path(__file__).parent / "fixtures" / "trade2_stats.json.gz", "rt"))
LISTED = load_mods()
UNLISTED = unlisted_mods(STATS, LISTED)
INDEX = build_index(LISTED + UNLISTED)
NOTABLES = load_notables()

EVASION = "explicit.stat_2106365538"          # global, the amulet's
EVASION_LOCAL = "explicit.stat_124859000"     # "(Local)" twin, armour's
HYBRID = "explicit.stat_1177404658"           # Global Armour, Evasion and ES

GLYPH_BEADS = """Item Class: Amulets
Rarity: Rare
Glyph Beads
Lunar Amulet
--------
Requirements:
Level: 60
--------
Item Level: 81
--------
+24(20-30) to maximum Energy Shield (implicit)
--------
{ Prefix Modifier "Agile" (Tier: 4) }
37(33-38)% increased Evasion Rating
{ Prefix Modifier "Sturdy" (Tier: 3) }
24(20-24)% increased Global Armour, Evasion and Energy Shield
{ Suffix Modifier "of the Salamander" (Tier: 4) }
+38(36-40)% to Fire Resistance
{ Suffix Modifier "of the Walrus" (Tier: 4) }
+37(36-40)% to Cold Resistance
{ Suffix Modifier "of the Storm" (Tier: 5) }
+33(31-35)% to Lightning Resistance
{ Suffix Modifier "of Plunder" (Tier: 3) }
16(15-18)% increased Rarity of Items found
"""


def filters_at(relax):
    item = itemtext.parse(GLYPH_BEADS)
    query = build_query(item, category_for(item), INDEX, NOTABLES, relax=relax)
    out = []
    for f in query["query"]["stats"][0]["filters"]:
        out.append((f.get("id"), (f.get("value") or {}).get("min")))
    for group in query["query"]["stats"][1:]:
        out.append((tuple(f["id"] for f in group["filters"]),
                    (group["filters"][0].get("value") or {}).get("min")))
    return out


def test_an_unlisted_mod_resolves_from_the_stats_table():
    entry = match_mod("37% increased Evasion Rating", INDEX)
    assert entry is not None and entry.weight == 0
    assert entry.ids == [EVASION]
    assert entry.local_ids == (EVASION_LOCAL,), "the (Local) twin rides along"
    assert match_mod("24% increased Global Armour, Evasion and Energy Shield",
                     INDEX).ids == [HYBRID]


def test_the_allowlist_keeps_its_say_over_weight():
    """An allowlisted wording is never shadowed by the table's copy of it."""
    assert match_mod("+45 to maximum Life", INDEX).weight == 3
    assert all(e.text != "# to maximum Life" for e in UNLISTED)


def test_a_wording_with_several_ids_keeps_them_all():
    """As the allowlist does for "# to Spirit": an OR group, never a guess."""
    texts = {}
    for entry in next(g for g in STATS["result"] if g["id"] == "explicit")["entries"]:
        texts.setdefault(entry["text"], []).append(entry["id"])
    twins = {t: ids for t, ids in texts.items()
             if len(ids) > 1 and not t.endswith(" (Local)")}
    unlisted = {e.text: e for e in UNLISTED}
    checked = [t for t in twins if t in unlisted]
    assert checked, "the fixture has no unlisted wording with two ids"
    for text in checked:
        assert sorted(unlisted[text].ids) == sorted(twins[text])


def test_the_first_rung_carries_every_mod_at_its_floor():
    ids = dict(filters_at(0))
    assert ids[EVASION] == 33, "the amulet's global id, at the range floor"
    assert ids[HYBRID] == 20


def test_unlisted_mods_are_tagged_and_cohere_like_any_other():
    """The hybrid names armour, evasion and energy shield: it belongs with
    the evasion roll and the ES implicit, not in the unrelated bin. Live it
    was widened away while the evasion roll it coheres with was kept —
    weight 0 and no tags left roll percentile to decide between them."""
    entry = match_mod("24% increased Global Armour, Evasion and Energy Shield", INDEX)
    assert set(entry.tags) >= {"armour", "evasion", "es", "defence"}
    assert set(match_mod("37% increased Evasion Rating", INDEX).tags) >= {"evasion", "defence"}
    stats = {stat for stat, _ in filters_at(2)}
    assert HYBRID in stats, "coheres with evasion and ES, so it survives widening"


def test_unlisted_mods_do_not_score():
    mods = item_mods(itemtext.parse(GLYPH_BEADS))
    assert score_mods(mods, INDEX) == score_mods(mods, build_index(LISTED))


def test_map_and_monster_wordings_are_not_gear_mods():
    """A waystone's mods are difficulty, searched through the tooltip totals
    and never as floors — "Monster Elemental Resistances ≥ 30" asks for a
    HARDER stone, the wrong direction. The generator already refuses these
    wordings; the runtime has to refuse the same ones."""
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    for text in ("+30% Monster Elemental Resistances",
                 "Monsters Break Armour equal to 29% of Physical Damage dealt",
                 "Players have 25% less Cooldown Recovery Rate",
                 "Area has patches of Chilled Ground"):
        assert match_mod(text, INDEX) is None, text

    stone = itemtext.parse(
        (Path(__file__).parent / "fixtures" / "items" / "GhostExpedition.txt").read_text())
    query = build_query(stone, category_for(stone), INDEX, NOTABLES)
    assert query["query"]["stats"][0]["filters"] == [], "totals only"


def jewel(*mods, base="Time-Lost Ruby"):
    return itemtext.parse(f"Item Class: Jewels\nRarity: Rare\nWoe Wish\n{base}\n--------\n"
                          "Item Level: 80\n--------\n" + "\n".join(
                              f'{{ Prefix Modifier "x" (Tier: 1) }}\n{mod}' for mod in mods))


def asked(item, relax=0):
    query = build_query(item, category_for(item), INDEX, NOTABLES, relax=relax)["query"]
    return query.get("type"), {f["id"] for group in query["stats"] for f in group["filters"]}


def test_a_time_lost_jewel_is_searched_on_what_it_grants_in_its_radius():
    """None of its mods had an id, so each was priced as any jewel: 1 exalted."""
    base, ids = asked(jewel(
        "Small Passive Skills in Radius also grant 3(2-3)% increased Armour",
        "Notable Passive Skills in Radius also grant 9(6-10)% increased Critical Damage Bonus",
        "Notable Passive Skills in Radius also grant Minions have 9(6-10)% increased"
        " Critical Hit Chance"))
    assert ids == {"explicit.stat_3858398337", "explicit.stat_2359002191",
                   "explicit.stat_3628935286"}
    assert base == "Time-Lost Ruby"


def test_an_ordinary_jewel_is_searched_without_its_base():
    base, ids = asked(jewel("12(8-12)% increased Attack Damage", base="Ruby"))
    assert base is None and ids


def test_a_mod_for_no_buyer_does_not_break_a_defence_amulet():
    """A trap amulet that rolled armour and energy shield crashed the search."""
    item = itemtext.parse(GLYPH_BEADS.replace(
        '16(15-18)% increased Rarity of Items found', '+2 to Level of all Trap Skills'))
    assert asked(item)[1]


@pytest.mark.parametrize("text, asked, shown", [
    ("You take 28% of damage from Blocked Hits", {"max": 28}, "≤ 28"),
    ("Skills have -1.75 seconds to Cooldown", {"max": -1.75}, "≤ -1.75"),
    ("112% increased Charges per use", {"max": 112}, "≤ 112"),
    ("38% increased Charges gained", {"min": 38}, "≥ 38"),
])
def test_a_drawback_asks_for_at_most_ours(text, asked, shown):
    """A floor asked for the copies as bad as ours or worse."""
    item = {"rarity": "unique", "name": "Doomgate", "baseType": "Braced Tower Shield",
            "itemClass": "Shields", "explicitMods": [text]}
    query, lines = (build_query(item, "armour.shield", INDEX, {}),
                    explain_query(item, INDEX, {}))
    assert query["query"]["stats"][0]["filters"][0]["value"] == asked
    assert lines[-1].endswith(shown)


def test_the_implicit_of_a_base_asks_for_the_worst_drawback_it_can_have():
    text = ("18% of Damage taken from Hits bypasses Energy Shield"
            " if Energy Shield is below half")
    item = {"rarity": "rare", "name": "x", "baseType": "y", "itemClass": "Talismans",
            "implicitMods": [text], "modRanges": {text: (18, 15, 25)}}
    values = [f["value"] for g in build_query(item, "weapon.talisman", INDEX, {})["query"]["stats"]
              for f in g["filters"]]
    assert values == [{"max": 25}]


def test_a_defence_is_local_to_armour_only():
    entry = INDEX["# to evasion rating"]
    assert stat_ids_for(entry, "armour.gloves") == ("explicit.stat_53045048",)
    for wearers in ("accessory.ring", "armour.quiver", "weapon.spear"):
        assert stat_ids_for(entry, wearers) == ("explicit.stat_2144192055",)


def test_a_mod_is_asked_for_under_the_id_its_slot_is_listed_with():
    """Wording and id of every mod seen three times or more on a slot, over
    18,697 listed rares. Crit on a weapon and attack speed on gloves once went
    out under an id no such listing has, and matched nothing."""
    seen = json.loads(gzip.decompress(
        (Path(__file__).parent / "fixtures" / "listed_ids.json.gz").read_bytes()))
    wrong = [(category, text, ids)
             for category, mods in seen.items() for text, ids in mods.items()
             if (entry := INDEX.get(text)) and not set(ids) & set(stat_ids_for(entry, category))
             and "pseudo.pseudo_increased_movement_speed" not in entry.ids]
    assert len(seen) > 20 and wrong == []


def test_several_of_a_thing_match_the_sites_wording_for_one():
    for text, listed in [("Has 2 Charm Slots", "Has # Charm Slot"),
                         ("Loads 2 additional Bolts", "Loads an additional Bolt"),
                         ("You can apply an additional Curse",
                          "You can apply # additional Curses")]:
        entry = match_mod(text, INDEX)
        assert entry and entry.text.casefold() == listed.casefold()


def test_no_two_of_the_sites_wordings_differ_only_in_how_many():
    """Else one of them would be searched under the other's id."""
    texts = {normalize_mod(entry.text) for entry in LISTED + UNLISTED}
    assert len({countless(text) for text in texts}) == len(texts)


@pytest.mark.parametrize("slots, floor", [("2(1-3) Charm Slots", 2), ("1(1-2) Charm Slot", 1)])
def test_a_belt_is_held_against_belts_with_as_many_charm_slots(slots, floor):
    belt = itemtext.parse(f"Item Class: Belts\nRarity: Rare\nDoom Cord\nHeavy Belt\n--------\n"
                          f"Item Level: 80\n--------\n{{ Implicit Modifier }}\nHas {slots}\n"
                          "--------\n+90 to maximum Life\n")
    asked = [f for g in build_query(belt, "accessory.belt", INDEX, {})["query"]["stats"]
             for f in g["filters"] if f["id"] == "implicit.stat_1416292992"]
    assert asked == [{"id": "implicit.stat_1416292992", "value": {"min": floor}}]
    assert unsearched_rows(belt, INDEX, {}) == []
