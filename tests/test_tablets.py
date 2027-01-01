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


# --- which mods a search keeps -------------------------------------------

def _stat(mod, text, *ids):
    return {"mod": mod, "text": text, "ids": list(ids)}


MAGIC, PACK = "map has #% increased magic monsters", "#% increased pack size in map"
SHRINES, GOLD = "map contains # additional shrines", "#% increased gold found in map"
SHRINE, TRIBUTE = "map contains an additional shrine", "favours cost #% reduced tribute"
RARITY = "#% increased rarity of items found in map"
FOG = "delirium fog in map dissipates #% slower"
TABLE = {
    "bases": {
        "Abyss Tablet": {"items": 300, "mods": {
            MAGIC: [0.1, 0.2, 35], PACK: [0.2, 0.5, 7], SHRINES: [0.1, 0.3, 1],
            GOLD: [-0.3, 0.0, 30], TRIBUTE: [-0.4, 0.0, 25]}},
        "Breach Tablet": {"items": 300, "mods": {MAGIC: [2.0, 0.2, 35]}}},
    "stats": {
        MAGIC: _stat(MAGIC, "Map has #% increased Magic Monsters", "explicit.a"),
        PACK: _stat(PACK, "#% increased Pack Size in Map", "explicit.b"),
        SHRINE: _stat(SHRINES, "Map contains an additional Shrine", "explicit.c", "explicit.d"),
        SHRINES: _stat(SHRINES, "Map contains # additional Shrines", "explicit.c", "explicit.d"),
        GOLD: _stat(GOLD, "#% increased Gold found in Map", "explicit.e"),
        RARITY: _stat(RARITY, "#% increased Rarity of Items found in Map", "explicit.f"),
        TRIBUTE: _stat(TRIBUTE, "Favours cost #% reduced Tribute", "explicit.g"),
        FOG: _stat(FOG, "Delirium Fog in Map dissipates #% slower", "explicit.h")}}
ROLLED = ("Map has 40(30-40)% increased Magic Monsters", "9(5-9)% increased Pack Size in Map",
          "Map contains an additional Shrine", "31% increased Gold found in Map",
          "Favours cost 25(20-30)% reduced Tribute",
          "12% increased Rarity of Items found in Map", "Nobody has seen this 5% mod")


@pytest.fixture
def rolled(monkeypatch):
    monkeypatch.setattr("sox.valuation.tablets.load_tablet_mods", lambda: TABLE)
    # No tablet rolls the seven mods this one has, so the site's limit is off.
    monkeypatch.setattr("sox.valuation.query.COMPLEXITY_LIMIT", 99)

    def build(base="Abyss Tablet", rarity="Rare", mods=ROLLED):
        item = tablet(10, rarity, base)
        parsed = itemtext.parse("X\n--------\n" + "\n".join(
            f'{{ Prefix Modifier "x" (Tier: 1) }}\n{text}' for text in mods))
        item.update({name: parsed[name] for name in ("explicitMods", "modRanges", "modTiers")})
        return item
    return build


def lines(item, relax=0):
    return explain_query(item, MODS, {}, relax=relax)[2:]


def test_the_mod_that_moves_the_ask_most_is_given_up_last(rolled):
    assert lines(rolled()) == [
        "#% increased Pack Size in Map ≥ 9", "Map contains an additional Shrine",
        "Map has #% increased Magic Monsters ≥ 40", "#% increased Gold found in Map ≥ 31",
        "Favours cost #% reduced Tribute ≥ 25",
        "#% increased Rarity of Items found in Map ≥ 12"]
    assert lines(rolled(), RELAX_STEPS.index(1)) == ["#% increased Pack Size in Map ≥ 9"]
    assert lines(rolled(), RELAX_STEPS.index(0)) == []


def test_the_order_is_the_bases_own(rolled):
    assert lines(rolled("Breach Tablet"))[0] == "Map has #% increased Magic Monsters ≥ 40"


def test_a_mod_without_a_number_is_asked_for_under_any_of_its_ids(rolled):
    groups = [g for g in query(rolled())["stats"] if g["type"] == "count"]
    assert groups == [{"type": "count", "value": {"min": 1}, "filters": [
        {"id": "explicit.c", "value": {}}, {"id": "explicit.d", "value": {}}]}]


def test_two_of_them_are_the_same_mod_at_a_higher_roll(rolled):
    item = rolled(mods=(ROLLED[0], "Map contains 2 additional Shrines"))
    assert lines(item)[0] == "Map contains # additional Shrines ≥ 2"


def test_less_of_a_cost_is_asked_for_as_the_site_files_it(rolled):
    """"20% reduced Tribute" is -20 of an increase, and more of it is lower."""
    filters = query(rolled())["stats"][0]["filters"]
    assert {"id": "explicit.g", "value": {"max": -25}} in filters


def test_slower_is_filed_as_a_minus_and_shown_as_it_reads(rolled):
    item = rolled(mods=("Delirium Fog in Map dissipates 24% slower",))
    assert query(item)["stats"][0]["filters"][-1] == {"id": "explicit.h", "value": {"max": -24}}
    assert lines(item) == ["Delirium Fog in Map dissipates #% slower ≥ 24"]


def test_only_a_mod_the_site_does_not_know_is_unsearched(rolled):
    assert candidates.unsearched_rows(rolled(), MODS, {}) == [
        ("Nobody has seen this 5% mod", "unsearchable")]


def test_a_unique_tablet_is_still_its_flag(rolled):
    assert "#% increased Pack Size in Map ≥ 9" not in lines(rolled(rarity="Unique"))


def test_the_shipped_table_names_a_stat_for_every_measured_mod():
    from sox.valuation.tablets import load_tablet_mods

    table = load_tablet_mods()
    assert len(table["bases"]) == 8
    named = {stat["mod"] for stat in table["stats"].values()}
    for base in table["bases"].values():
        assert base["items"] >= 300 and set(base["mods"]) <= named
