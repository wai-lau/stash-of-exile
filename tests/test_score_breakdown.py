"""The score, and what the report says each mod did for it."""

from pathlib import Path

from sox import itemtext
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import RELAX_STEPS, build_query

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()

ITEM = itemtext.parse(
    (Path(__file__).parent / "fixtures" / "items" / "RareItem.txt").read_text()
)


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _stat_ids(query):
    """Every stat id the query asks for, and-filters and or-groups alike."""
    out = []
    for group in query["query"]["stats"]:
        out += [f["id"] for f in group["filters"]]
    return out


def test_explain_selection_reports_notables_for_jewels():
    from sox.valuation.query import explain_selection

    group, stats = explain_selection(load("MegalomaniacJewel"), MODS, NOTABLES)
    assert group == "notable"
    assert all(s.startswith("Allocates ") for s in stats)


def test_unrevealed_desecrated_mods_are_useless_but_occupy_slots():
    """Unrevealed mods have no known stat, so they are worth nothing.

    They are not free either: they hold an affix slot a buyer would otherwise
    craft into, so they must reduce the open-affix bonus like a junk mod.
    """
    from sox.valuation.candidates import item_mods, used_affixes

    text = (
        "Item Class: Body Armours\nRarity: Rare\nDoom Guardian\nVaal Cuirass\n"
        "--------\nItem Level: 82\n--------\n"
        '{ Prefix Modifier "Athlete\'s" (Tier: 1) }\n+96(90-99) to maximum Life\n'
        "{ Desecrated Prefix Modifier }\nUnrevealed Prefix Modifier\n"
        "{ Desecrated Suffix Modifier }\nUnrevealed Suffix Modifier\n"
    )
    item = itemtext.parse(text)

    assert len(item["unrevealedMods"]) == 2
    # Never scored, never searched.
    assert not any("Unrevealed" in m for m in item_mods(item))
    assert not any("Unrevealed" in m for m in item["explicitMods"])
    # But they still consume slots: 1 real mod + 2 unrevealed.
    assert used_affixes(item) == 3


def test_unrevealed_mods_reduce_the_open_affix_bonus():
    from sox.valuation.candidates import open_affix_bonus

    base = ("Item Class: Body Armours\nRarity: Magic\nVaal Cuirass\n"
            "--------\nItem Level: 82\n--------\n"
            "{ Prefix Modifier }\n+96 to maximum Life\n")
    clean = itemtext.parse(base)
    veiled = itemtext.parse(
        base + "{ Desecrated Prefix Modifier }\nUnrevealed Prefix Modifier\n"
    )
    clean_bonus, _ = open_affix_bonus(clean, mod_score=3, has_premium=True)
    veiled_bonus, veiled_reason = open_affix_bonus(veiled, mod_score=3, has_premium=True)
    assert clean_bonus == 1, "2 capacity - 1 real = 1 open"
    assert (veiled_bonus, veiled_reason) == (0, ""), "the unrevealed mod fills it"


def test_open_slots_add_nothing_on_a_rare():
    """Listed rares with open slots ask less than their mods add up to."""
    from sox.valuation.candidates import open_affix_bonus

    rare = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nDoom Guardian\nVaal Cuirass\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+96 to maximum Life\n")
    assert open_affix_bonus(rare, mod_score=6, has_premium=True) == (0, "")


def test_unrevealed_mod_without_a_number_still_occupies_a_slot():
    """"Unrevealed Suffix Modifier" carries no digits.

    The mod-shape filter drops lines with no number, which silently gave the
    item a free affix slot it does not have.
    """
    from sox.valuation.candidates import used_affixes

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nDragon Bane\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "Adds 121 to 183 Cold Damage\n"
        "Adds 6 to 102 Lightning Damage\n"
        "+21 to Intelligence\n"
        "Leeches 8.66% of Physical Damage as Life\n"
        "Gain 66 Life per enemy killed\n"
        "Unrevealed Suffix Modifier\n"
    )
    assert item["unrevealedMods"] == ["Unrevealed Suffix Modifier"]
    assert used_affixes(item) == 6, "5 revealed + 1 unrevealed fills the item"


def test_score_line_shows_how_the_total_was_reached():
    from sox.valuation.allowlists import load_bases
    from sox.valuation.candidates import score_gear

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nDragon Bane\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "Adds 121 to 183 Cold Damage\nAdds 6 to 102 Lightning Damage\n"
    )
    total, reason = score_gear(item, MODS, load_bases())
    # The total is printed on its own line; the reason lists the components
    # beneath it, so it must NOT repeat the total.
    assert "mods" in reason and "ilvl" in reason
    assert total > 0
    assert "elemental" not in reason, "two mods for one buyer are not yet a cluster"


def test_breakdown_rows_plus_coherence_sum_to_the_total():
    """The rows ARE the explanation, so they must add up to the number.

    Coherence is reported on its own line rather than as a row, so it is
    added back here — if it were double counted or dropped, the printed
    breakdown would stop matching the score.
    """
    from sox.valuation.allowlists import load_bases
    from sox.valuation.candidates import coherence_of, score_gear, score_rows

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nDragon Bane\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "Adds 121 to 183 Cold Damage\n"
        "Adds 6 to 102 Lightning Damage\n"
        "+21 to Intelligence\n"
        "Leeches 8.66% of Physical Damage as Life\n"
        "Gain 66 Life per enemy killed\n"
        "Unrevealed Suffix Modifier\n"
    )
    base_rules = load_bases()
    total, _ = score_gear(item, MODS, base_rules)
    rows = score_rows(item, MODS, base_rules)
    _, _, bonus = coherence_of(item, MODS)
    assert sum(w for _, w, _ in rows if isinstance(w, int)) + bonus == total


def test_mods_carry_the_archetype_they_serve():
    from sox.valuation.allowlists import load_bases
    from sox.valuation.candidates import score_rows

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "Adds 121 to 183 Cold Damage\nAdds 6 to 102 Lightning Damage\n"
        "+21 to Intelligence\n"
    )
    rows = {text: tag for text, _, tag in score_rows(item, MODS, load_bases())}
    assert rows["Adds 121 to 183 Cold Damage"] == "elemental"
    # No archetype of its own — it serves no elemental buyer — but it is
    # still searched, as the Intelligence total, last in the ladder and first
    # to go when the search widens.
    assert rows["+21 to Intelligence"] == "pseudo"


def test_searched_mods_are_reported_in_the_items_own_wording():
    """The breakdown lists the item's text; the query lists the allowlist's.

    Highlighting needs them matched up, or nothing would ever be marked.
    """
    from sox.valuation.allowlists import load_notables
    from sox.valuation.query import explain_selection, searched_item_texts

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "Adds 121 to 183 Cold Damage\nAdds 6 to 102 Lightning Damage\n"
        "+21 to Intelligence\n"
    )
    notables = load_notables()
    _, canonical = explain_selection(item, MODS, notables)
    actual = searched_item_texts(item, MODS, notables)

    assert "Adds 121 to 183 Cold Damage" in actual, "item wording, not the template"
    assert len(actual) == len(canonical)
    # Cohering mods lead; Intelligence trails them rather than being dropped.
    assert canonical.index("Adds # to # Cold Damage") < canonical.index("# to Intelligence")


def test_penetration_is_offensive_not_defensive():
    """Penetration cuts through the ENEMY's resistance.

    Matching the word "Resistance" filed it as a defence, clustering it with
    life and resistance rolls for coherence.
    """
    by_text = {m.text: m for m in load_mods()}
    pen = by_text["Damage Penetrates #% Cold Resistance"]
    assert "defence" not in pen.tags
    assert "resistance" not in pen.tags
    assert "elemental" in pen.tags


def test_a_skill_name_is_not_a_defence():
    by_text = {m.text: m for m in load_mods()}
    for text in ("+# to Level of all Armour Breaker Skills",
                 "+# to Level of all Arctic Armour Skills"):
        assert "defence" not in by_text[text].tags, text
        assert "armour" not in by_text[text].tags, text


def test_named_skills_get_the_tags_of_what_they_actually_are():
    """Verified against the PoE2 wikis, not inferred from the name."""
    by_text = {m.text: m for m in load_mods()}
    breaker = by_text["+# to Level of all Armour Breaker Skills"]
    assert {"attack", "melee", "physical"} <= set(breaker.tags)

    arctic = by_text["+# to Level of all Arctic Armour Skills"]
    assert {"spirit", "elemental"} <= set(arctic.tags), "a Spirit gem, cold buff"

    piercing = by_text["+# to Level of all Armour Piercing Rounds Skills"]
    assert {"attack", "projectile"} <= set(piercing.tags), "crossbow ammunition"


def test_minion_defences_do_not_carry_the_players_defence_tags():
    """Minion life is not your life, and must not cluster with it."""
    for entry in load_mods():
        if entry.subject in ("minion", "companion", "totem"):
            assert not {"defence", "life", "es", "armour", "evasion",
                        "resistance"} & set(entry.tags), entry.text


def test_the_report_names_the_stats_the_query_asked_for():
    """Spirit read as ignored on a chest whose price rested on it.

    +61 to Spirit went into every rung of the search — as an or-group over
    the two ids a listing can carry it under — while the breakdown reported
    it at rung 0 and dropped it at rung 2. The two were derived separately
    from the same item; now the report reads off the query.
    """
    from sox.valuation.query import explain_selection

    item = load("SpiritLifeChest")
    for step in range(len(RELAX_STEPS)):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=step)
        _, reported = explain_selection(item, MODS, NOTABLES, relax=step)
        spirit = any(i == "explicit.stat_3981240776" for i in _stat_ids(query))
        assert spirit == ("# to Spirit" in reported), f"rung {step}"


def test_highlights_respect_the_rung_that_priced():
    """One assembly decides what the breakdown lights up.

    cli appended every implicit unconditionally, so the ring's implicit lit
    up cyan at a rung that had dropped the chaos total it rides in.
    """
    from sox.valuation.equipment import defence_mod_texts
    from sox.valuation.query import searched_item_texts

    ring = load("MinionRing")
    lit = searched_item_texts(ring, MODS, NOTABLES, relax=1)
    assert "+13% to Chaos Resistance" not in lit, "its total was dropped"
    assert "+13% to Chaos Resistance" in searched_item_texts(
        ring, MODS, NOTABLES, relax=0), "at rung 0 the total is searched"

    armour = load("ArmourHighValueRareItem")
    covered = defence_mod_texts(armour)
    assert covered, "fixture must carry defence mods"
    lit = searched_item_texts(armour, MODS, NOTABLES)
    assert set(covered) <= set(lit), "equipment-filter mods are searched too"


def test_explain_query_prints_each_filter_with_its_floor():
    from sox.valuation.query import explain_query

    ring = load("MinionRing")
    exact = explain_query(ring, MODS, NOTABLES, relax=0)
    assert "total chaos resistance ≥ 30" in exact, "implicit 10 + explicit 20"
    assert "Minions deal #% increased Damage ≥ 20" in exact
    relaxed = explain_query(ring, MODS, NOTABLES, relax=1)
    assert not any("chaos" in line for line in relaxed), "dropped at rung 1"


def test_unsearched_rows_name_the_mods_the_price_ignores():
    """The ring's chaos res and phys damage were in the rung-0 query and the
    widened rung dropped them; the Warden's deflection mods were never
    searchable at all. The section must say which is which."""
    from sox.valuation.candidates import unsearched_rows

    ring = load("MinionRing")
    rows = dict(unsearched_rows(ring, MODS, NOTABLES, relax=1))
    assert rows["+23% to Chaos Resistance"] == "widened away"
    assert rows["Adds 9 to 18 Physical Damage to Attacks"] == "widened away"
    assert rows["+13% to Chaos Resistance"] == "widened away"
    assert not any("Minions" in text for text in rows)

    assert unsearched_rows(ring, MODS, NOTABLES, relax=0) == []

    warden = load("ForgottenWardenTwiceCorrupted")
    rows = dict(unsearched_rows(warden, MODS, NOTABLES, relax=0))
    assert rows["+76 to Deflection Rating per 50 missing Energy Shield"] == "unsearchable"


def test_explanation_matches_the_rung_used():
    """The display must not show more stats than the rung kept."""
    from sox.valuation.query import RELAX_STEPS, explain_selection

    at_rung_2 = RELAX_STEPS[2]
    _, stats = explain_selection(ITEM, MODS, NOTABLES, relax=2)
    assert len(stats) <= at_rung_2


def test_the_explanation_only_names_stats_the_query_actually_asks_for():
    """A mod covered by an equipment filter is not searched as a stat.

    Reporting it named a buyer group the query never asked for: once a mace's
    damage mods had all become one DPS filter, it still read "searched as
    elemental" with no elemental stat in the query at all.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query, explain_selection

    mace = itemtext.parse(
        "Item Class: One Hand Maces\nRarity: Rare\nPain Ram\nBandit Mace\n"
        "--------\nPhysical Damage: 100-200\nCold Damage: 58-97\n"
        "Attacks per Second: 1.55\n--------\nItem Level: 80\n--------\n"
        "{ Prefix Modifier }\nAdds 58(40-60) to 97(80-110) Cold Damage\n"
        "{ Prefix Modifier }\n127(100-129)% increased Physical Damage\n"
        "{ Suffix Modifier }\nLeeches 7.85(5-8)% of Physical Damage as Mana\n"
        "{ Suffix Modifier }\n+2 to Level of all Attack Skills\n"
    )
    group, stats = explain_selection(mace, MODS, NOTABLES)
    assert "Adds # to # Cold Damage" not in stats, "that is the DPS filter"
    assert group != "elemental", "no elemental stat is searched"
    assert set(stats) == {"# to Level of all Attack Skills",
                          "Leeches #% of Physical Damage as Mana"}

    # And the explanation matches what the query really contains.
    ids = [f["id"] for g in build_query(mace, category_for(mace), MODS, NOTABLES)[
        "query"]["stats"] for f in g["filters"]]
    assert len(ids) == len(stats)
