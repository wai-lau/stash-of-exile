"""The branches of the item parser no real capture walks.

A parser that misreads does not fail. The item is priced as a slightly
different one, and nothing on screen says so.
"""

import pytest

from sox.itemtext import parse, parse_rolls

HEAD = "Item Class: Bows\nRarity: Rare\nOblivion Strike\nRider Bow"


def item(*sections: str, head: str = HEAD) -> dict:
    return parse("\n--------\n".join((head, *sections)))


@pytest.mark.parametrize("rarity, frame", [
    ("Normal", 0), ("Magic", 1), ("Rare", 2), ("Unique", 3), ("Gem", 4),
    ("Currency", 5), ("Quest", 0),
])
def test_the_rarity_line_sets_the_frame(rarity, frame):
    assert item(head=f"Item Class: X\nRarity: {rarity}\nThing")["frameType"] == frame


def test_text_with_nothing_in_it_is_refused():
    with pytest.raises(ValueError, match="empty item text"):
        parse("\n--------\n   \n")


def test_a_plain_item_carries_no_flag_and_no_gem_level():
    plain = item("Item Level: 80")
    assert plain["identified"] is True
    assert [plain[flag] for flag in (
        "corrupted", "twiceCorrupted", "sanctified", "mirrored")] == [False] * 4
    assert "gemLevel" not in plain and "note" not in plain
    assert plain["ilvl"] == 80


@pytest.mark.parametrize("line, changed", [
    ("Corrupted", {"corrupted": True}),
    ("Twice Corrupted", {"corrupted": True, "twiceCorrupted": True}),
    ("Mirrored", {"mirrored": True}),
    ("Unidentified", {"identified": False}),
    ("Unidentified (Tier 4)", {"identified": False, "unidentifiedTier": 4}),
])
def test_a_flag_changes_its_own_field_and_nothing_else(line, changed):
    plain, flagged = item("Item Level: 80"), item("Item Level: 80", line)
    assert {k: v for k, v in flagged.items() if plain.get(k, "none") != v} == changed


@pytest.mark.parametrize("text, count", [
    ("Stack Size: 7/20", 7), ("Stack Size: 1,234/5,000", 1234), ("Stack Size: /20", 1),
])
def test_a_stack_is_what_is_held_not_what_fits(text, count):
    assert item(text)["stackSize"] == count


@pytest.mark.parametrize("text, rolls", [
    ("-3(0-5)% to Chaos Resistance", [(-3.0, -5.0, 0.0)]),
    # A range that carries a sign of its own is taken as written.
    ("-5(-10-10)% to Cold Resistance", [(-5.0, -10.0, 10.0)]),
    # Nothing is lost by a roll of nought, so its range is not turned over.
    ("0(0-5)% increased Rarity", [(0.0, 0.0, 5.0)]),
])
def test_the_sign_goes_to_the_range_only_when_the_roll_has_it_alone(text, rolls):
    assert parse_rolls(text) == rolls


WIDE_SECOND = "Adds 50(49-51) to 20(1-30) Fire Damage"
WIDE_FIRST = "Adds 20(1-30) to 50(49-51) Fire Damage"


@pytest.mark.parametrize("line", [WIDE_FIRST, WIDE_SECOND])
@pytest.mark.parametrize("header", ["", '{ Prefix Modifier "Hot" (Tier: 4) }\n'])
def test_a_line_of_two_rolls_is_judged_on_the_wider_range(line, header):
    """The narrow one is full whatever was rolled, so it says nothing."""
    assert list(item(header + line)["modRanges"].values()) == [(20.0, 1.0, 30.0)]


def test_only_the_mod_marked_crafted_is_listed_as_crafted():
    """Each crafted mod raises the mods' price, so one too many is a wrong price."""
    parsed = item('{ Prefix Modifier "Hale" (Tier: 7) }\n+40(40-49) to maximum Life\n'
                  '{ Suffix Modifier "of Skill" }\n8(8-10)% increased Attack Speed (crafted)')
    assert parsed["explicitMods"] == ["+40 to maximum Life", "8% increased Attack Speed"]
    assert parsed["craftedMods"] == ["8% increased Attack Speed"]
    assert parsed["modTiers"] == {"+40 to maximum Life": 7}, "no tier printed, none stored"


def test_a_marker_with_no_mod_before_it_is_not_a_mod():
    parsed = item('{ Prefix Modifier "Hale" }\n(rune)\n+40 to maximum Life')
    assert parsed["explicitMods"] == ["+40 to maximum Life"]
    assert parsed["runeMods"] == []


def test_a_property_keeps_what_follows_its_first_colon():
    parsed = item("Grants Skill: Level 20 Herald: Ash\nQuality: +20% (augmented)")
    assert [(p["name"], p["values"][0][0]) for p in parsed["properties"]] == [
        ("Grants Skill", "Level 20 Herald: Ash"), ("Quality", "+20%")]


def test_what_is_not_a_property_of_the_item_is_left_out_of_them():
    """A heading with nothing after it, and the lines other fields hold."""
    parsed = item("Physical Damage: 36-61\nWeapon Range:\nItem Level: 80\nRequires: Level 51")
    assert [p["name"] for p in parsed["properties"]] == ["Physical Damage"]
    assert parsed["explicitMods"] == []


def test_a_mod_under_a_property_is_still_a_mod():
    parsed = item("Grants Skill: Level 20 Spirit Vessel\n+40 to maximum Life\nOld and tired")
    assert parsed["explicitMods"] == ["+40 to maximum Life"]


@pytest.mark.parametrize("line, kept", [
    ("Glimmers at dusk (implicit)", True),      # the game's own word for a stat
    ("Your Totems cannot be Zapped", True),     # a stat verb
    ("Glimmers at dusk", False),
    ("The cannoneer immunised the havens", False),
])
def test_a_line_with_no_number_needs_a_reason_to_be_a_mod(line, kept):
    parsed = item(line)
    assert bool(parsed["explicitMods"] + parsed["implicitMods"]) is kept


@pytest.mark.parametrize("header", ["", '{ Suffix Modifier "of X" (Tier: 1) }\n'])
def test_an_unrevealed_mod_is_counted_apart(header):
    parsed = item(header + "Unrevealed Suffix Modifier (desecrated)\n+40 to maximum Life")
    assert parsed["unrevealedMods"] == ["Unrevealed Suffix Modifier"]
    assert parsed["explicitMods"] == ["+40 to maximum Life"]
    assert parsed["desecratedMods"] == []


def test_a_crafted_mod_counts_with_advanced_descriptions_off_too():
    """The marker is printed either way. Read only under a mod header, the
    same item had a different mods price by a setting of the game."""
    parsed = item("+40 to maximum Life\n8% increased Attack Speed (crafted)")
    assert parsed["explicitMods"] == ["+40 to maximum Life", "8% increased Attack Speed"]
    assert parsed["craftedMods"] == ["8% increased Attack Speed"]


@pytest.mark.parametrize("head, block", [
    ("Item Class: Charms\nRarity: Magic\nSilver Charm",
     "Lasts 3.40 (augmented) Seconds\nConsumes 20 of 60 (augmented) Charges on use\n"
     "Currently has 0 Charges\nYour speed is unaffected by Slows"),
    ("Item Class: Life Flasks\nRarity: Magic\nUltimate Life Flask",
     "Recovers 920 Life over 3 Seconds\nConsumes 10 of 75 Charges on use\n"
     "Currently has 75 Charges"),
])
def test_what_a_flask_says_of_its_charges_is_no_mod(head, block):
    """Read as mods they were five red "unsearchable" rows on every charm."""
    parsed = item("Quality: +14% (augmented)\n" + block, "Item Level: 80",
                  "51% increased Charges", head=head)
    assert parsed["explicitMods"] == ["51% increased Charges"]
    assert parsed["properties"] == [{"name": "Quality", "values": [["+14%", 0]]}]
