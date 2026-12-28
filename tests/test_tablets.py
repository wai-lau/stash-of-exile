"""A tablet is bought as a base with so many uses left, then on its mods."""

import pytest

from sox import itemtext
from sox.valuation import candidates
from sox.valuation.allowlists import load_mods
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import RELAX_STEPS, build_query, explain_query
from sox.valuation.tablets import USES_ID

MODS = build_index(load_mods())


def tablet(uses, rarity="Rare", base="Abyss Tablet", mark=""):
    name = "Transcendental Incitement\n" if rarity == "Rare" else ""
    header = "" if mark else "{ Implicit Modifier }\n"
    left = f"{uses} use{'' if uses == 1 else 's'} remaining{mark}"
    return itemtext.parse(
        f"Item Class: Tablet\nRarity: {rarity}\n{name}{base}\n--------\nItem Level: 81\n"
        f"--------\n{header}Adds Abysses to a Map{mark}\n{left}\n--------\n"
        '{ Prefix Modifier "Teeming" (Tier: 1) }\nMap has 40(30-40)% increased Magic Monsters\n')


def query(item, relax=0):
    return build_query(item, category_for(item), MODS, {}, relax=relax)["query"]


def uses(item, relax=0):
    return [f["value"] for f in query(item, relax)["stats"][0]["filters"] if f["id"] == USES_ID]


@pytest.mark.parametrize("mark", ["", " (implicit)"])
def test_the_uses_left_are_read_and_are_no_mod(mark):
    item = tablet(3, mark=mark)
    assert item["usesLeft"] == 3
    assert item["implicitMods"] == ["Adds Abysses to a Map"]
    assert item["explicitMods"] == ["Map has 40% increased Magic Monsters"]


@pytest.mark.parametrize("rarity", ["Normal", "Magic", "Rare"])
def test_a_tablet_is_searched_on_its_base_whatever_its_rarity(rarity):
    """A rare Abyss asked 170 ex up and a rare Irradiated 17 (2026-12-28)."""
    assert query(tablet(10, rarity))["type"] == "Abyss Tablet"


def test_any_other_rare_is_still_searched_without_its_base():
    ring = itemtext.parse("Item Class: Rings\nRarity: Rare\nDoom Loop\nRuby Ring\n"
                          "--------\nItem Level: 80\n--------\n+90 to maximum Life\n")
    assert "type" not in query(ring)


@pytest.mark.parametrize("left, rarity, wanted", [
    (10, "Rare", {"min": 10}), (12, "Magic", {"min": 12}),
    (9, "Rare", {"min": 9, "max": 9}), (3, "Magic", {"min": 3, "max": 9}),
    (4, "Unique", {"min": 4}), (1, "Rare", {"min": 1, "max": 9}),
])
def test_a_used_tablet_is_never_held_against_a_full_one(left, rarity, wanted):
    assert uses(tablet(left, rarity)) == [wanted]


def test_a_unique_with_its_one_use_needs_no_floor():
    assert uses(tablet(1, "Unique")) == []


def test_widening_drops_the_mods_and_keeps_the_uses():
    for relax in range(len(RELAX_STEPS)):
        assert uses(tablet(4), relax) == [{"min": 4, "max": 9}]


@pytest.mark.parametrize("left, said", [
    (10, "uses left ≥ 10"), (9, "uses left 9"), (4, "uses left 4 to 9")])
def test_the_report_states_both(left, said):
    lines = explain_query(tablet(left), MODS, {})
    assert lines[0] == "rare · Abyss Tablet" and said in lines


def test_what_the_base_does_is_not_listed_as_unsearched():
    assert all("Abysses" not in text and "remaining" not in text
               for text, _ in candidates.unsearched_rows(tablet(10), MODS, {}))


def test_a_tablet_without_the_line_is_searched_as_before():
    item = tablet(10)
    del item["usesLeft"]
    assert uses(item) == []
