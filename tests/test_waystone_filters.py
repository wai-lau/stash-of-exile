"""The totals a waystone is searched on, and how the report words them."""

from pathlib import Path

from sox import itemtext
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import RELAX_STEPS, build_query

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def test_a_waystone_is_searched_on_every_total_its_tooltip_shows():
    """0.5 welded a fixed loot line onto every waystone mod and the tooltip
    sums them: Item Rarity, Pack Size, Monster Rarity, Monster Effectiveness,
    Waystone Drop Chance. A buyer reads those five and nothing else, so the
    comparable is a stone at least as good on all five. (Before 0.5 only item
    rarity moved the price, measured live; monster rarity is now the loot
    stat and the old measurement is void.)

    Filter ids verified against /api/trade2/data/filters -> map_filters:
    "Monster Effectiveness" is what the API labels map_magic_monsters."""
    item = load("RareMapFakeAllProps")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    filters = query["query"]["filters"]["map_filters"]["filters"]
    assert filters == {
        "map_tier": {"min": 16}, "map_iir": {"min": 17},
        "map_packsize": {"min": 20}, "map_rare_monsters": {"min": 32},
        "map_magic_monsters": {"min": 45}, "map_bonus": {"min": 90},
    }


def test_a_waystone_tier_is_a_floor_not_a_pin():
    """The tier comes from the base name, and it is a minimum like every
    other constraint: a higher tier is at least as good, and there is no
    maximum anywhere in the search. RareMap is a pre-0.5 stone: revives are
    never searched and its "Rare Monsters" is the old label, not the
    tooltip's "Monster Rarity"."""
    item = load("RareMap")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    filters = query["query"]["filters"]["map_filters"]["filters"]
    assert filters == {"map_tier": {"min": 14}, "map_packsize": {"min": 34},
                       "map_bonus": {"min": 75}}


def test_waystone_stats_survive_every_widening_rung():
    """Like a defence total, a waystone stat is the honest measure of the
    item, so widening trims mods around it and never the stat itself."""
    item = load("RareMapFakeAllProps")
    for step in range(len(RELAX_STEPS)):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=step)
        filters = query["query"]["filters"]["map_filters"]["filters"]
        assert filters["map_iir"] == {"min": 17}, f"rung {step} dropped the stat"


def test_gear_carries_no_map_filters():
    item = load("RareItem")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    assert "map_filters" not in query["query"]["filters"]


def test_the_report_words_the_waystone_stats_off_the_query():
    """Same discipline as the stat ladder: the wording the report shows is
    derived from the filters the query sends, so the two cannot drift."""
    from sox.valuation.waystones import waystone_stat_texts

    item = load("RareMapFakeAllProps")
    assert waystone_stat_texts(item, category_for(item)) == [
        "tier 16+", "item rarity 17%+", "pack size 20%+", "monster rarity 32%+",
        "effectiveness 45%+", "drop chance 90%+",
    ]


def test_a_waystones_loot_score_weighs_rares_over_whites():
    """From the tooltip totals, not the mods, weighted by the loot each is
    expected to add (docs/waystones.md)."""
    from sox.valuation.waystones import loot_score

    # 37 * 0.9 + 16 * 0.9 + 24 * 0.7 = 64.5 -> the integer, and the band is its
    assert loot_score(load("GhostExpedition")) == (65, "run it")
    # 32 * 0.9 + 20 * 0.9 + 45 * 0.6 + 17 * 0.7 = 85.7
    assert loot_score(load("RareMapFakeAllProps")) == (86, "juice it")
    assert loot_score(load("RareItem")) is None
