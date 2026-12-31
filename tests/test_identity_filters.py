"""The lines that say what an item is: notables, flags and granted skills."""

from pathlib import Path

from sox import itemtext
from sox.valuation import candidates
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.classify import ItemClass, classify
from sox.valuation.mods import build_index
from sox.valuation.query import RELAX_STEPS, build_query, explain_selection

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()

# A unique tablet's biome. Measured live 2026-08-19 against Runes of Aldur:
# the Forest variant asked 55 ex over 8,620 listings while Desert, Grass,
# Swamp and Water sat at 1-3 ex, and both the index and the exchange report
# one price — 1 exalted — for all 26,357 Mastered Domains regardless of biome.
FOREST = "explicit.stat_864099561"


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _corrupted(name):
    """The fixture with a Corrupted line, as the game prints one."""
    text = (FIXTURES / f"{name}.txt").read_text().rstrip("\n")
    return itemtext.parse(text + "\n--------\nCorrupted\n")


def _warden_text():
    return Path("tests/fixtures/items/ForgottenWardenTwiceCorrupted.txt").read_text()


def _stat_ids(query):
    """Every stat id the query asks for, and-filters and or-groups alike."""
    out = []
    for group in query["query"]["stats"]:
        out += [f["id"] for f in group["filters"]]
    return out


def _wand():
    return itemtext.parse(
        Path("tests/fixtures/items/WandRareItem.txt").read_text()
    )


def test_notables_use_the_enchant_group():
    """Verified live: explicit.* returns 0 results, enchant.* returns matches.

    The same numeric id exists under explicit, crafted and enchant; only the
    enchant one matches listed jewels.
    """
    assert NOTABLES, "notable table must not be empty"
    assert all(i.startswith("enchant.stat_") for ids in NOTABLES.values() for i in ids)


def test_notable_query_uses_exact_ids_and_no_minimum():
    item = load("MegalomaniacJewel")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    filters = query["query"]["stats"][0]["filters"]
    assert filters, "expected notable filters"
    assert all(f["id"].startswith("enchant.stat_") for f in filters)
    assert all(f["value"] == {} for f in filters), "notables have no numeric min"
    assert query["query"]["name"] == "Megalomaniac"


def test_the_granted_skill_survives_a_leading_property_line():
    """`Grants Skill:` sits in its own section here, but when it heads a mod
    block the colon used to make the parser read the whole block as properties
    and drop every mod under it."""
    from sox.valuation.stat_filters import granted_skill_filter

    item = itemtext.parse(_warden_text())
    assert granted_skill_filter(item) == {
        "id": "skill.spirit_vessel_companion", "value": {"min": 20}
    }

    inline = itemtext.parse(
        "Item Class: Body Armours\nRarity: Unique\nX\nPrimal Markings\n"
        "--------\nEnergy Shield: 414\n--------\nItem Level: 84\n--------\n"
        "Grants Skill: Level 20 Spirit Vessel\n"
        "+24(20-30) to Dexterity\n"
    )
    assert granted_skill_filter(inline) is not None
    assert inline["explicitMods"] == ["+24 to Dexterity"], "the mod survived"


def test_a_unique_tablet_is_searched_by_its_name():
    """The name is gated on rarity, not on the pricing class.

    A unique Tablet classifies as ENDGAME — the class picks the market, and
    endgame items have no index — so gating on ItemClass.UNIQUE left the name
    off entirely and the search asked for every unique tablet in the game.
    """
    item = load("UniqueTabletForest")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    assert classify(item) is ItemClass.ENDGAME, "the class is not what decides"
    assert query["query"]["name"] == "Mastered Domain"


def test_a_flag_mod_is_searched_with_no_minimum():
    """The biome IS the item, and it carries no number to search at.

    Priced without it the query returned every biome sorted by price, so a
    Desert tablet at 1 exalted set the price of a Forest one worth 55.
    """
    item = load("UniqueTabletForest")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    assert query["query"]["stats"][0]["filters"] == [{"id": FOREST, "value": {}}]


def test_the_unscalable_annotation_is_not_part_of_the_mod():
    """The game tags map mods nothing can scale; the stats table does not.

    "Map also counts as a Forest Map — Unscalable Value" against a table that
    says "Map also counts as a Forest Map" matched nothing at all.
    """
    from sox.valuation.mods import normalize_mod

    assert (normalize_mod("Map also counts as a Forest Map — Unscalable Value")
            == normalize_mod("Map also counts as a Forest Map"))


def test_widening_drops_mods_around_a_flag_and_never_the_flag():
    """Same rule as a notable: widening must not change what is being
    searched for. A Mastered Domain without its biome is one of 26,357."""
    from sox.valuation.query import RELAX_STEPS

    item = load("UniqueTabletForest")
    for step in range(len(RELAX_STEPS)):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=step)
        assert query["query"]["stats"][0]["filters"] == [{"id": FOREST, "value": {}}]


def test_a_rare_map_flag_is_left_alone():
    """Only a unique's flags are identity. On a rare the mods are value, and
    the allowlist is what says which of them a buyer pays for."""
    item = load("RareMap")
    query = build_query(item, category_for(item), MODS, NOTABLES)
    ids = [f["id"] for f in query["query"]["stats"][0]["filters"]]
    assert "explicit.stat_3477720557" not in ids, "Shocked Ground is not identity"
    assert all(f.get("value") != {} for f in query["query"]["stats"][0]["filters"])


def test_an_uncorrupted_amulets_instill_is_never_searched():
    """The buyer can instill their own, so the notable is not the good.
    Searched, it pinned "Allocates Warlord Leader" through every rung while
    the amulet's +3 minion skills and its ES were widened away, and the
    price was any rare amulet carrying that notable."""
    item = load("EnhancementAmulet")
    assert not item["corrupted"]
    for step in range(len(RELAX_STEPS)):
        ids = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=step))
        assert NOTABLES["The Soul Meridian"][0] not in ids, f"rung {step}"
    assert _stat_ids(build_query(item, category_for(item), MODS, NOTABLES)), \
        "the mods are the search"


def test_the_report_says_the_instill_can_be_redone():
    item = load("EnhancementAmulet")
    rows = dict(candidates.unsearched_rows(item, MODS, NOTABLES))
    assert rows["Allocates The Soul Meridian — Unscalable Value"] == "re-instillable"
    group, _ = explain_selection(item, MODS, NOTABLES)
    assert group != "notable"


def test_a_corrupted_amulets_instill_is_locked_in_and_searched():
    """Corruption closes the socket: the instill cannot be redone, so it is
    bought with the item. Not identity the way a Megalomaniac's rolled
    notables are — it rides behind the archetype mods and widening gives
    it up before them."""
    item = _corrupted("EnhancementAmulet")
    assert item["corrupted"]
    exact = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES))
    assert NOTABLES["The Soul Meridian"][0] in exact
    deep = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=3))
    assert NOTABLES["The Soul Meridian"][0] not in deep
    assert deep, "the mods are what survive, not the anoint"


def test_a_skill_name_with_two_ids_searches_both():
    """Corpsewade Iron Greaves came back with no comparable listing at all.

    "Grants Skill: Level 18 Decompose" resolves to TWO stat ids — the plain
    skill and the triggered copy — and the item text says only the name. The
    resolver picked the shorter, skill.corpse_cloud, and these boots grant the
    triggered one: measured live, that id matched 0 listings where
    skill.corpse_cloud_triggered matched 1,806.
    """
    from sox.valuation.allowlists import load_skills
    from sox.valuation.stat_filters import granted_skill_filter

    assert load_skills()["Decompose"] == [
        "skill.corpse_cloud", "skill.corpse_cloud_triggered"]

    item = load("CorpsewadeBoots")
    skill = granted_skill_filter(item)
    assert skill["type"] == "count" and skill["value"] == {"min": 1}
    assert skill["filters"] == [
        {"id": "skill.corpse_cloud", "value": {"min": 18}},
        {"id": "skill.corpse_cloud_triggered", "value": {"min": 18}},
    ]


def test_an_unambiguous_skill_stays_one_filter():
    """Most skills carry exactly one id, and a count group would say nothing."""
    from sox.valuation.stat_filters import granted_skill_filter

    wand = load("WandRareItem")
    skill = granted_skill_filter(wand)
    assert skill is not None and "type" not in skill


def test_a_skill_count_group_is_a_stat_group_of_its_own():
    """A count group is never a member of the `and` list, and it stays exempt
    from the widening ladder: dropping the skill would not widen the search,
    it would change what is being searched for."""
    item = load("CorpsewadeBoots")
    for step in range(len(RELAX_STEPS)):
        stats = build_query(item, category_for(item), MODS, NOTABLES,
                            relax=step)["query"]["stats"]
        assert all("type" not in f for f in stats[0]["filters"])
        groups = [g for g in stats[1:]
                  if any(f["id"].startswith("skill.") for f in g["filters"])]
        assert len(groups) == 1, f"rung {step}"


def test_a_notable_is_looked_up_without_the_games_tag():
    """The amulet says "Allocates The Soul Meridian — Unscalable Value".

    The tag is the game's annotation, not part of the notable's name, and the
    table holds "The Soul Meridian". Left on, the lookup missed: the line
    scored nothing, went into no query, and the amulet was priced as though
    its enchant were not there. Searched for it, rung 0 matches one listing
    and rung 2 matches sixty-one.
    """
    from sox.valuation.mods import strip_annotation

    assert strip_annotation("The Soul Meridian — Unscalable Value") == "The Soul Meridian"

    # Corrupted, because an uncorrupted amulet's instill is never searched:
    # the buyer can redo it.
    item = _corrupted("EnhancementAmulet")
    group, stats = explain_selection(item, MODS, NOTABLES)
    assert group == "notable"
    assert "Allocates The Soul Meridian — Unscalable Value" in stats

    filters = build_query(item, category_for(item), MODS, NOTABLES)["query"]["stats"]
    ids = [f["id"] for g in filters for f in g["filters"]]
    assert NOTABLES["The Soul Meridian"][0] in ids
    assert NOTABLES["The Soul Meridian"][0].startswith("enchant.stat_")


def test_an_unset_rings_skill_slot_implicit_is_searched():
    """"Grants 1 additional Skill Slot" reported (unsearchable) on a rare —
    a lie: flag_mods carries implicit.stat_958696139 for it, and the slot is
    the whole reason an Unset Ring is bought. An implicit flag is the BASE's
    identity, so it must search at any rarity and survive every rung — a
    rare's search is not base-pinned, and this is what keeps the comparables
    Unset Rings."""
    from sox.valuation.candidates import unsearched_rows

    ring = load("UnsetRing")
    slot = {"id": "implicit.stat_958696139", "value": {}}
    query = build_query(ring, "accessory.ring", MODS, NOTABLES)
    assert slot in query["query"]["stats"][0]["filters"]

    group, _ = explain_selection(ring, MODS, NOTABLES)
    assert group != "variant", "a rare's archetype is its mods, not the flag"

    rows = dict(unsearched_rows(ring, MODS, NOTABLES))
    assert "Grants 1 additional Skill Slot" not in rows

    bare = build_query(ring, "accessory.ring", MODS, NOTABLES,
                       relax=len(RELAX_STEPS) - 1)
    assert slot in bare["query"]["stats"][0]["filters"], \
        "never priced as a bare ring"


def test_a_granted_skill_is_always_searched_at_its_own_level():
    """A Level 20 Chaos Bolt wand is not a bare wand.

    The granted skill and its level are the whole identity of a wand or
    sceptre, so the filter is exempt from the widening ladder: dropping it
    would not widen the search, it would search for a different item.
    """
    from sox.valuation.query import RELAX_STEPS, build_query
    from sox.valuation.stat_filters import granted_skill_filter

    def all_stats(query):
        return [f["id"] for g in query["query"]["stats"] for f in g["filters"]]

    wand = _wand()
    assert granted_skill_filter(wand) == {
        "id": "skill.chaosbolt", "value": {"min": 20}
    }
    for rung in range(len(RELAX_STEPS)):
        query = build_query(wand, category_for(wand), MODS, NOTABLES, relax=rung)
        assert all_stats(query)[0] == "skill.chaosbolt", (
            f"rung {rung} dropped the granted skill"
        )


def test_an_unlevelled_granted_skill_is_not_searched():
    """Every shield grants Raise Shield. Filtering on it constrains nothing,
    and there is no level to use as a minimum."""
    from sox.valuation.stat_filters import granted_skill_filter, granted_skill_text

    shield = itemtext.parse(
        Path("tests/fixtures/items/NormalShield.txt").read_text()
    )
    assert granted_skill_filter(shield) is None
    assert granted_skill_text(shield) == []


def test_the_granted_skill_shows_as_searched_not_ignored():
    from sox.valuation.candidates import score_rows
    from sox.valuation.stat_filters import granted_skill_text

    wand = _wand()
    assert granted_skill_text(wand) == ["Grants Skill: Level 20 Chaos Bolt"]
    rows = score_rows(wand, MODS, {})
    assert rows[0] == ("Grants Skill: Level 20 Chaos Bolt", None, "filter")
