"""When a unique is worth more than the index says, and so gets a search."""

from pathlib import Path

from sox import itemtext
from sox.scout import IndexEntry
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_uniques
from sox.valuation.mods import build_index

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
BASES = load_bases()
UNIQUES = load_uniques()


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _forgotten_warden(dex: int, life: int):
    """A real index-priced unique: 9 ex across 15,162 listings."""
    from sox.scout import IndexEntry

    item = itemtext.parse(
        "Item Class: Body Armours\nRarity: Unique\nForgotten Warden\n"
        "Primal Markings\n--------\nEvasion Rating: 965\nEnergy Shield: 295\n"
        "--------\nItem Level: 84\n--------\n"
        f"+85 to Deflection Rating per 50 missing Energy Shield\n"
        f"250% increased Evasion and Energy Shield\n"
        f"+{dex} to Dexterity\n"
        f"Companions have {life}% increased maximum Life\n"
        "12% of Damage from Deflected Hits is taken from Damageable "
        "Companion's Life before you\n"
    )
    entry = IndexEntry(
        name="Forgotten Warden", price_ex=9.0, quantity=15162,
        metadata={"explicit_mods": [
            "+(70-100) to Deflection Rating per 50 missing Energy Shield",
            "(200-300)% increased Evasion and Energy Shield",
            "+(20-30) to Dexterity",
            "Companions have (30-50)% increased maximum Life",
            "(10-15)% of Damage from Deflected Hits is taken from "
            "Damageable Companion's Life before you",
        ]},
    )
    return item, entry


def _warden_text():
    return Path("tests/fixtures/items/ForgottenWardenTwiceCorrupted.txt").read_text()


def test_megalomaniac_escalates_on_notables():
    item = load("MegalomaniacJewel")
    entry = IndexEntry("Megalomaniac", 1.0, 24992, {})
    verdict = candidates.assess(item, entry, MODS, BASES, UNIQUES)
    assert verdict.should_search, "index says 1ex; the notables are the value"
    assert verdict.reason == "notable"


def test_unique_absent_from_index_is_searched_not_abandoned():
    """We know its name, so a search can price it.

    Leaving it unpriced would be giving up with a usable option in hand.
    """
    from sox.valuation.candidates import should_search_unique

    item = itemtext.parse(
        "Item Class: Shields\nRarity: Unique\nSomeNewUnique\nTower Shield\n"
        "--------\nItem Level: 81\n"
    )
    assert should_search_unique(item, None, UNIQUES) == "not-indexed"


def test_roll_score_from_advanced_descriptions_needs_no_index():
    """PoE2 inlines actual(min-max), so roll quality is free to compute."""
    from sox.valuation.rolls import roll_score_from_item

    item = itemtext.parse(
        "Item Class: Shields\nRarity: Unique\nDoomgate\nBraced Tower Shield\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Unique Modifier }\n100(80-100)% increased Block chance\n"
        "{ Unique Modifier }\n150(100-150)% increased Armour\n"
    )
    assert roll_score_from_item(item) == 1.0

    floor = itemtext.parse(
        "Item Class: Shields\nRarity: Unique\nDoomgate\nBraced Tower Shield\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Unique Modifier }\n80(80-100)% increased Block chance\n"
        "{ Unique Modifier }\n100(100-150)% increased Armour\n"
    )
    assert roll_score_from_item(floor) == 0.0


def test_one_strong_roll_escalates_a_unique_the_mean_would_bury():
    """ANY roll in the top quarter is worth a search.

    The market prices a unique on the roll people buy it for. Forgotten Warden
    reported "47th percentile (average roll)" and took the index price while
    carrying a near-perfect Dexterity roll.
    """
    from sox.valuation.candidates import item_mods, should_search_unique
    from sox.valuation.rolls import roll_percentiles

    item, entry = _forgotten_warden(dex=29, life=32)
    percentiles = roll_percentiles(item_mods(item), entry.metadata)
    assert max(percentiles) >= 0.75 and sum(percentiles) / len(percentiles) < 0.75, (
        "the mean must hide the strong roll, or this proves nothing"
    )
    assert should_search_unique(item, entry, UNIQUES) == "good-roll"


def test_a_uniformly_mediocre_unique_still_takes_the_index_price():
    from sox.valuation.candidates import should_search_unique

    item, entry = _forgotten_warden(dex=25, life=40)
    assert should_search_unique(item, entry, UNIQUES) is None


def test_a_granted_skill_escalates_a_unique():
    """No unique in the scout index carries a granted skill, so the level ours
    grants is invisible to the index price."""
    from sox.valuation.candidates import should_search_unique
    from sox.scout import IndexEntry

    item = itemtext.parse(
        "Item Class: Wands\nRarity: Unique\nSomeWand\nWithered Wand\n"
        "--------\nItem Level: 82\n--------\n"
        "Grants Skill: Level 20 Chaos Bolt\n--------\n"
        "30% increased Chaos Damage\n"
    )
    entry = IndexEntry(name="SomeWand", price_ex=9.0, quantity=100,
                       metadata={"explicit_mods": ["(25-35)% increased Chaos Damage"]})
    assert should_search_unique(item, entry, UNIQUES) == "granted-skill"


def test_rolls_match_their_template_by_text_not_position():
    """One extra mod used to shift every roll onto the wrong range.

    This copy carries a corruption enhancement the index template has no entry
    for, so zipping the two lists in order scored Dexterity 24 against the
    Evasion range (200-300) and reported 0th, then Evasion 280 against
    Dexterity's (20-30) and reported 100th.
    """
    from sox.valuation.candidates import item_mods
    from sox.valuation.rolls import roll_percentiles

    item = itemtext.parse(_warden_text())
    entry_mods = [
        "+(70-100) to Deflection Rating per 50 missing Energy Shield",
        "(200-300)% increased Evasion and Energy Shield",
        "+(20-30) to Dexterity",
        "Companions have (30-50)% increased maximum Life",
        "(10-15)% of Damage from Deflected Hits is taken from "
        "Damageable Companion's Life before you",
    ]
    got = roll_percentiles(item_mods(item), {"explicit_mods": entry_mods})
    assert [round(p, 2) for p in got] == [0.2, 0.8, 0.4, 0.6, 0.8]
    # The corruption enhancement has no template and is skipped, not misaligned.
    assert len(got) == len(entry_mods)


def test_a_good_roll_on_a_unique_at_the_listing_floor_takes_the_index_price():
    """Erian's Cobble: fifteen mods, every one rolling from 0, indexed at
    1 ex. Almost every copy carries some roll in the top quarter — the odds
    are 1 - 0.75^15 — and each one spent two searches to learn it was worth
    1 ex. At the listing floor a roll has nothing to multiply; Forgotten
    Warden at 9 ex still escalates."""
    from dataclasses import replace

    from sox.valuation.candidates import should_search_unique

    item, entry = _forgotten_warden(dex=29, life=32)
    assert should_search_unique(item, entry, UNIQUES) == "good-roll"
    assert should_search_unique(item, replace(entry, price_ex=1.0), UNIQUES) is None
