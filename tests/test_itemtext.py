"""Parser tests against REAL clipboard captures.

Fixtures in tests/fixtures/items/ are genuine PoE2 item text taken from the
Exiled-Exchange-2 parser test suite, not hand-written approximations.
"""

from pathlib import Path

import pytest

from sox.itemtext import parse, parse_rolls, strip_rolls

FIXTURES = Path(__file__).parent / "fixtures" / "items"


def load(name: str) -> dict:
    return parse((FIXTURES / f"{name}.txt").read_text())


def test_strip_rolls_reduces_advanced_descriptions():
    assert strip_rolls("Adds 5(1-5) to 82(62-89) Lightning Damage") == \
        "Adds 5 to 82 Lightning Damage"
    assert strip_rolls("+57(41-60) to Accuracy Rating") == "+57 to Accuracy Rating"
    assert strip_rolls("15% increased Light Radius") == "15% increased Light Radius"


def test_parse_rolls_extracts_actual_and_range():
    assert parse_rolls("Adds 5(1-5) to 82(62-89) Lightning Damage") == \
        [(5.0, 1.0, 5.0), (82.0, 62.0, 89.0)]


def test_parse_rolls_keeps_the_sign_of_a_negative_roll():
    """The game prints a negative roll's range unsigned: "-30(30-30)%".

    The sign is on the roll and nowhere else, so read at face value the
    floor sat ABOVE the roll, and a resistance penalty was summed as if it
    were resistance.
    """
    assert parse_rolls("-30(30-30)% to all Elemental Resistances") == \
        [(-30.0, -30.0, -30.0)]
    assert parse_rolls("-25(20-40)% to all Elemental Resistances") == \
        [(-25.0, -40.0, -20.0)]
    # A range that does carry its signs is taken as written, not flipped twice.
    assert parse_rolls("-25(-40--20)% to all Elemental Resistances") == \
        [(-25.0, -40.0, -20.0)]


def test_a_negative_roll_parses_to_a_negative_range():
    item = load("RondelOfFragility")
    assert item["modRanges"]["-30% to all Elemental Resistances"] == \
        (-30.0, -30.0, -30.0)
    assert "-30% to all Elemental Resistances" in item["explicitMods"]


def test_rare_item_header():
    item = load("RareItem")
    assert item["itemClass"] == "Bows"
    assert item["rarity"] == "Rare"
    assert item["name"] == "Oblivion Strike"
    assert item["baseType"] == "Rider Bow"
    assert item["frameType"] == 2
    assert item["ilvl"] == 80


def test_rare_item_mods_are_plain_text():
    item = load("RareItem")
    assert "Adds 5 to 82 Lightning Damage" in item["explicitMods"]
    assert "+57 to Accuracy Rating" in item["explicitMods"]
    # A single modifier can carry several stat lines.
    assert "15% increased Light Radius" in item["explicitMods"]


def test_rare_item_captures_tiers_and_ranges():
    item = load("RareItem")
    assert item["modTiers"]["Adds 5 to 82 Lightning Damage"] == 4
    assert item["modTiers"]["+57 to Accuracy Rating"] == 1
    actual, lo, hi = item["modRanges"]["+57 to Accuracy Rating"]
    assert (actual, lo, hi) == (57.0, 41.0, 60.0)


def test_rare_item_properties():
    item = load("RareItem")
    props = {p["name"]: p["values"][0][0] for p in item["properties"]}
    assert props["Physical Damage"] == "36-61"
    assert props["Critical Hit Chance"] == "5.00%"


def test_normal_item_has_base_but_no_name():
    item = load("NormalItem")
    assert item["rarity"] == "Normal"
    assert item["name"] is None
    assert item["baseType"] == "Superior Divine Crown"
    props = {p["name"]: p["values"][0][0] for p in item["properties"]}
    assert props["Armour"] == "174"        # "(augmented)" stripped
    assert props["Energy Shield"] == "60"


def test_magic_item_single_name_line():
    item = load("MagicItem")
    assert item["rarity"] == "Magic"
    assert item["baseType"] == "Crackling Temple Maul of the Brute"
    assert item["frameType"] == 1


def test_unique_item_and_flavour_text_is_not_a_mod():
    item = load("UniqueItem")
    assert item["rarity"] == "Unique"
    assert item["name"] == "The Eternal Spark"
    assert item["baseType"] == "Crystal Focus"
    assert "56% increased Energy Shield" in item["explicitMods"]
    joined = " ".join(item["explicitMods"])
    assert "stormcloud" not in joined, "flavour text must not be parsed as a mod"


def test_implicit_mods_are_separated():
    item = load("RareWithImplicit")
    assert item["implicitMods"], "expected at least one implicit"
    assert not set(item["implicitMods"]) & set(item["explicitMods"])


def test_fractured_mods_are_separated():
    item = load("FracturedItem")
    assert item["fracturedMods"], "expected a fractured mod"


def test_waystone_parses():
    item = load("RareMap")
    assert item["itemClass"] == "Waystones"
    assert item["ilvl"] >= 1


def test_every_fixture_parses_without_error():
    names = sorted(p.stem for p in FIXTURES.glob("*.txt"))
    assert len(names) >= 20
    for name in names:
        item = load(name)
        assert item["rarity"] is not None, f"{name} has no rarity"


@pytest.mark.parametrize("name", ["UncutSkillGem", "UncutSpiritGem", "UncutSupportGem"])
def test_uncut_gems_expose_level(name):
    """Uncut gems name their level, and the index keys on exactly that string.

    "Uncut Skill Gem (Level 19)" is both the clipboard name and the
    poe2scout key, so no reconstruction is needed.
    """
    item = load(name)
    assert item["gemLevel"] is not None
    assert f"(Level {item['gemLevel']})" in item["baseType"]


def test_rune_and_fractured_markers_route_by_line_not_header():
    """A per-line marker overrides the modifier block it sits in."""
    item = load("FracturedItem")
    assert any("Physical Damage" in m for m in item["runeMods"])
    assert any("Physical Damage" in m for m in item["fracturedMods"])
    joined = " ".join(item["fracturedMods"] + item["runeMods"])
    assert "(fractured)" not in joined and "(rune)" not in joined


def test_trade_note_is_not_a_modifier():
    """A copied listing carries "Note: ~b/o 1 aug" — the seller's price."""
    item = parse(
        "Item Class: Shields\nRarity: Normal\nPolished Targe\n"
        "--------\nBlock chance: 25%\n--------\nItem Level: 54\n"
        "--------\nNote: ~b/o 1 aug\n"
    )
    assert item["note"] == "~b/o 1 aug"
    assert not any("Note:" in m for m in item["explicitMods"])


def test_roll_ranges_are_captured_outside_modifier_blocks():
    """Desecrated and rune mods print their range inline, with no header.

    Without the range they carry no roll quality, which decides both the roll
    score and which mods survive when a search widens.
    """
    item = parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "98(78-118)% increased Cold Damage (desecrated)\n"
        "16(12-20)% increased Freeze Buildup (desecrated)\n"
    )
    assert item["modRanges"]["98% increased Cold Damage"] == (98.0, 78.0, 118.0)
    assert "98% increased Cold Damage" in item["desecratedMods"]


def test_a_bare_enhancement_heads_a_block_like_any_other():
    """An enhancement can head its block with nothing else at all.

    "{ Enhancement }" over "Allocates The Soul Meridian" was not recognised as
    a header, so the brace line itself parsed as a modifier: it printed in the
    score breakdown as a mod and counted as an affix the item does not spend.

    It lands in enchantMods for the same reason a Corruption Enhancement
    does — no prefix or suffix slot, and the enchant group is where the trade
    API keeps it.
    """
    item = load("EnhancementAmulet")
    assert not any("{" in text for text in item["explicitMods"])
    assert item["enchantMods"] == [
        "Allocates The Soul Meridian — Unscalable Value"]
    assert len(item["explicitMods"]) == 5, "the five real affixes, and no brace"


def test_value_less_waystone_mods_are_still_mods():
    """"Players are periodically Cursed with Elemental Weakness", "Monsters
    are Armoured": no number, no verb the flavour-text filter knew, and the
    danger line never saw the curse."""
    item = parse(
        "Item Class: Waystones\nRarity: Rare\nDoom Route\nWaystone (Tier 15)\n"
        "--------\nItem Level: 80\n--------\n"
        "Players are periodically Cursed with Elemental Weakness\n"
        "Monsters are Armoured\nMonsters are Evasive\n"
    )
    assert item["explicitMods"] == [
        "Players are periodically Cursed with Elemental Weakness",
        "Monsters are Armoured", "Monsters are Evasive",
    ]


def test_a_value_less_line_with_a_marker_is_a_mod():
    """Rage Dash, live: "Your speed is Unaffected by Slows while Sprinting
    (implicit)" — no number, none of the verbs the flavour-text filter knew —
    and the corrupted boots went to market with the implicit on neither the
    searched list nor the unsearched one. The marker is the game's own word
    that the line is a stat, whatever it says."""
    item = parse(
        "Item Class: Boots\nRarity: Rare\nRage Dash\nCryptic Leggings\n"
        "--------\nArmour: 544 (augmented)\n--------\nItem Level: 82\n--------\n"
        "Your speed is Unaffected by Slows while Sprinting (implicit)\n"
        "--------\n+80 to Armour\n25% increased Movement Speed\n--------\nCorrupted\n"
    )
    assert item["implicitMods"] == ["Your speed is Unaffected by Slows while Sprinting"]
    assert item["explicitMods"] == ["+80 to Armour", "25% increased Movement Speed"]
    assert item["corrupted"]


def test_a_value_less_wording_the_stats_table_lists_is_a_mod():
    """Without advanced descriptions a suffix has no header and no marker.
    A bare "Your speed is unaffected by Slows" is a wording GGG's table
    lists, not flavour text, and stays a mod."""
    item = parse(
        "Item Class: Boots\nRarity: Rare\nRage Dash\nCryptic Leggings\n"
        "--------\nItem Level: 82\n--------\n"
        "+80 to Armour\nYour speed is unaffected by Slows\n"
    )
    assert item["explicitMods"] == ["+80 to Armour", "Your speed is unaffected by Slows"]


def test_a_cosmetic_skin_line_is_not_a_mod():
    """Dragon Edge, live: "Has Skysliver Skin. You can reclaim this by
    shift-clicking this item." was an explicit mod, reported unsearchable.
    It is a microtransaction, not a stat — the verb rule saw "has"."""
    from sox.itemtext import _looks_like_mod, parse

    skin = "Has Skysliver Skin. You can reclaim this by shift-clicking this item."
    assert not _looks_like_mod(skin)
    item = parse(
        "Item Class: Spears\nRarity: Rare\nDragon Edge\nAkoyan Spear\n"
        "--------\nItem Level: 80\n--------\n"
        "{ Suffix Modifier \"of Skill\" (Tier: 3) — Attack, Speed }\n"
        "24(20-24)% increased Attack Speed\n"
        f"--------\n{skin}\n--------\nCorrupted\n"
    )
    assert item["explicitMods"] == ["24% increased Attack Speed"]
    assert item["corrupted"] is True
