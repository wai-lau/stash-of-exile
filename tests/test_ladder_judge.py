"""One judge for the ladder.

Rage Dash, live: ES boots with 25% movement, 80% of elemental resistance
and a junk shock-duration roll. The two Energy Shield mods ride the
equipment filter, so the archetype judge that files the pseudo totals saw
an ES item and put the resistance total behind the archetype — while the
judge that orders the stat filters saw only what was left over (movement,
shock), found no cluster, and ranked shock duration as if it served the
buyer. Rung 3 kept movement + shock and dropped the resistances: 42
listings at 5 ex for boots the resistances made worth more.
"""

import gzip
import json
from pathlib import Path

from sox import itemtext
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.mods import build_index, unlisted_mods
from sox.valuation.categories import category_for
from sox.valuation.query import build_query, explain_query, explain_selection

STATS = json.load(gzip.open(
    Path(__file__).parent / "fixtures" / "trade2_stats.json.gz", "rt"))
LISTED = load_mods()
INDEX = build_index(LISTED + unlisted_mods(STATS, LISTED))
NOTABLES = load_notables()

RESISTANCE = "pseudo.pseudo_total_elemental_resistance"
SHOCK_DURATION = "explicit.stat_99927264"

RAGE_DASH = """Item Class: Boots
Rarity: Rare
Rage Dash
Cryptic Leggings
--------
Energy Shield: 112 (augmented)
--------
Requires: Level 65, 92 Int
--------
Item Level: 82
--------
{ Prefix Modifier "Hellion's" (Tier: 2) — Speed }
25(20-25)% increased Movement Speed
{ Prefix Modifier "Seething" (Tier: 4) — Defences }
+34(30-38) to maximum Energy Shield
{ Prefix Modifier "Shimmering" (Tier: 5) — Defences }
42(39-42)% increased Energy Shield
{ Suffix Modifier "of the Volcano" (Tier: 3) — Elemental, Fire, Resistance }
+35(31-35)% to Fire Resistance
{ Suffix Modifier "of the Ice" (Tier: 1) — Elemental, Cold, Resistance }
+45(41-45)% to Cold Resistance
{ Suffix Modifier "of Insulation" (Tier: 1) — Elemental, Lightning, Ailment }
56(56-60)% reduced Shock duration on you
--------
Corrupted
"""


def _ids(item, relax):
    query = build_query(item, category_for(item), INDEX, NOTABLES, relax=relax)
    return [f["id"] for f in query["query"]["stats"][0]["filters"]]


def test_the_resistance_total_outlives_a_junk_mod_on_an_es_item():
    """Generic value every buyer pays for goes behind the archetype, but
    ahead of a mod that serves nobody — whichever judge is asked."""
    item = itemtext.parse(RAGE_DASH)
    group, _ = explain_selection(item, INDEX, NOTABLES)
    assert group == "es", "the ES mods behind the equipment filter name the buyer"
    ids = _ids(item, relax=3)  # cap 2
    assert RESISTANCE in ids
    assert SHOCK_DURATION not in ids


def test_a_pseudo_stat_that_is_not_a_total_reads_as_its_mod():
    """Movement speed searches under a pseudo id but is no sum of anything;
    the line printed its id — "total pseudo.pseudo increased movement
    speed" — where the mod's wording belongs."""
    lines = explain_query(itemtext.parse(RAGE_DASH), INDEX, NOTABLES)
    assert "#% increased Movement Speed ≥ 20" in lines
    assert not any("pseudo.pseudo" in line for line in lines)


def test_the_mods_behind_an_equipment_filter_are_shown():
    """Searched through the item's displayed total rather than as stats,
    the ES mods appeared in neither list — and "as es" had no visible
    cause. The filter is part of the query, so it is a line of it."""
    lines = explain_query(itemtext.parse(RAGE_DASH), INDEX, NOTABLES)
    es = [line for line in lines if line.startswith("energy shield ≥ ")]
    assert len(es) == 1, lines
    assert "+34 to maximum Energy Shield" in es[0]
    assert "42% increased Energy Shield" in es[0]


def test_movement_speed_is_generic_value_whoever_the_buyer_is():
    """Every boots buyer filters on movement speed first, whatever their
    build — it is generic value like a resistance, not a mod serving some
    other buyer. Classed unrelated on ES boots it outlived the junk beside
    it only by weight, and would go before the resistance total."""
    from sox.valuation.mods import match_mod, survival_class

    movement = match_mod("25% increased Movement Speed", INDEX)
    rarity = match_mod("30% increased Rarity of Items found", INDEX)
    assert survival_class(movement, "es") == 1, "generic, not unrelated"
    assert survival_class(movement, "minion") == 1
    assert survival_class(rarity, "es") == 2, "rarity serves a buyer of its own"


MINION_LEVELS = "explicit.stat_2162097452"
MAX_ES = "explicit.stat_2482852589"


def _amulet():
    return itemtext.parse((Path(__file__).parent / "fixtures" / "items"
                           / "MinionEsAmulet.txt").read_text())


def test_a_defence_cluster_does_not_demote_the_build_mod():
    """Armageddon Charm, live: two unlisted ES rolls — weight 0 — elected
    "es" on an amulet, the +3 minion skills became unrelated and was the
    first thing widened away, and the ES rolls were the last two standing.
    A defence family names what the item IS, not who buys it: under one,
    a build-defining mod is the only line that names a buyer, and the
    defence rolls are the generic value every buyer pays for."""
    item = _amulet()
    for step in range(4):
        assert MINION_LEVELS in _ids(item, step), f"rung {step}"
    assert _ids(item, 4) == [MINION_LEVELS], "the last stat standing"
    # The ES rolls are generic value: kept behind the build mod, ahead of
    # the spell damage that serves nobody here.
    assert MAX_ES in _ids(item, 2)


def test_under_a_defence_family_the_build_mod_leads_and_the_rolls_are_generic():
    from sox.valuation.mods import match_mod, survival_class

    minion = match_mod("+3 to Level of all Minion Skills", INDEX)
    es = match_mod("33% increased maximum Energy Shield", INDEX)
    spell = match_mod("24% increased Spell Damage", INDEX)  # weight 2
    assert survival_class(minion, "es") == 0
    assert survival_class(es, "es") == 1
    assert survival_class(spell, "es") == 2
    # A real buyer is still a buyer: minion levels on an attack item are
    # unrelated, as before.
    assert survival_class(minion, "attack") == 2
