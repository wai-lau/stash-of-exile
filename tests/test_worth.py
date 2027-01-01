"""What a rare's mods add up to, slot by slot, without a search."""

import gzip
import json
import math
from pathlib import Path

import pytest

from sox import itemtext
from sox.valuation.categories import category_for
from sox.valuation.mods import normalize_mod
from sox.valuation.properties import quality_percent
from sox.valuation.worth import (
    ROLL_CAP,
    ask_for,
    estimate,
    features,
    load_worth,
    week_range,
)

FIXTURES = Path(__file__).parent / "fixtures" / "items"
TABLE = {
    "league": "Test", "measured": "2026-12-25", "divine_ex": 300.0,
    "sale": {"low": {"rate": [-4.4, -0.38, -0.51], "most": 8, "week": [2.8, 6.8]},
             "mods": {"rate": [-5.2, -0.23, -0.39], "most": 16, "week": [0.5, 1.5]}},
    "slots": {"accessory.ring": {
        "items": 500, "miss": 3.0, "base": math.log(10.0),
        # [having it, per typical roll, the typical roll]
        "mods": {"# to maximum life": [0.0, math.log(2.0), 50.0]},
        "rest": {"fractured": math.log(1.5), "ilvl": 0.0},
    }},
}


def ring(*mods: str, rarity: str = "Rare") -> dict:
    return itemtext.parse(
        f"Item Class: Rings\nRarity: {rarity}\nDoom Loop\nGold Ring\n"
        "--------\nItem Level: 80\n--------\n" + "".join(f"{m}\n" for m in mods))


def life(roll: int, marker: str = "") -> str:
    return f"{{ Prefix Modifier }}\n+{roll} to maximum Life{marker}"


def test_a_roll_counts_against_the_slots_typical_one():
    assert estimate(ring(life(50)), TABLE).price_ex == pytest.approx(20.0)
    assert estimate(ring(life(100)), TABLE).price_ex == pytest.approx(40.0)
    # Past the cap nothing was measured, so nothing more is paid.
    assert estimate(ring(life(500)), TABLE).price_ex == pytest.approx(10 * 2 ** ROLL_CAP)


def test_a_mod_the_slot_never_measured_is_named_not_guessed():
    worth = estimate(ring(life(50), "{ Suffix Modifier }\n10% increased Test Speed"), TABLE)
    assert worth.price_ex == pytest.approx(20.0)
    assert worth.unmeasured == ("10% increased Test Speed",)


def test_quality_sockets_and_runes_are_part_of_the_price():
    item = itemtext.parse(
        "Item Class: Boots\nRarity: Rare\nDoom Tread\nRawhide Boots\n--------\n"
        "Quality: +28% (augmented)\n--------\nSockets: S S\n--------\nItem Level: 80\n"
        "--------\n12% increased Armour (rune)\n--------\n" + life(50))
    rest = features(item)[1]
    assert (rest["quality"], rest["quality past 20"]) == (1.0, pytest.approx(0.8))
    assert [rest[f"{n}+ sockets"] for n in (1, 2, 3)] == [1.0, 1.0, 0.0]
    assert rest["runes"] == 1.0
    slot = {**TABLE["slots"]["accessory.ring"],
            "rest": {"quality": math.log(1.5), "quality past 20": math.log(2.0) / 0.8,
                     "2+ sockets": math.log(1.2), "3+ sockets": math.log(9.0)}}
    worth = estimate(item, {**TABLE, "slots": {"armour.boots": slot}})
    assert worth.price_ex == pytest.approx(20 * 1.5 * 2 * 1.2)
    # One line each, and none for what the slot has no figure for.
    assert dict(worth.rows) == {"+50 to maximum Life": pytest.approx(2.0),
                                "quality": pytest.approx(3.0),
                                "rune sockets": pytest.approx(1.2)}


def test_a_rings_quality_counts_though_it_raises_no_total():
    item = itemtext.parse(
        "Item Class: Rings\nRarity: Rare\nDoom Loop\nGold Ring\n--------\n"
        "Quality (Mana Modifiers): +20% (augmented)\n--------\nItem Level: 80\n--------\n"
        + life(50))
    assert features(item)[1]["quality"] == 1.0
    assert quality_percent(item) == 0


def test_a_fractured_mod_counts_as_the_mod_and_as_fractured():
    worth = estimate(ring(life(50, " (fractured)")), TABLE)
    assert worth.price_ex == pytest.approx(30.0)
    assert dict(worth.rows)["a fractured mod"] == pytest.approx(1.5)


def test_the_estimate_follows_the_divine():
    assert estimate(ring(life(50)), TABLE, divine_ex=600.0).price_ex == pytest.approx(40.0)


def test_under_the_floor_the_mods_hardly_move_the_price():
    """A rare with nothing to it still asks something: under the floor the
    estimate falls by a fifth of what the mods say, above it by all of it."""
    table = {**TABLE, "floor": [math.log(40.0), 0.2]}
    assert estimate(ring(life(100)), table).price_ex == pytest.approx(40.0)
    assert estimate(ring(life(150)), table).price_ex == pytest.approx(80.0)
    assert estimate(ring(life(50)), table).price_ex == pytest.approx(40 * 0.5 ** 0.2)
    # The floor is in the table's exalted, so it moves with the divine too.
    assert estimate(ring(life(100)), table, divine_ex=600.0).price_ex == pytest.approx(80.0)


def test_no_estimate_passes_the_dearest_asks_of_its_slot():
    """A near-perfect crossbow multiplied out to 24 million exalted, on a slot
    whose dearest listing asked 330,000."""
    slot = TABLE["slots"]["accessory.ring"]
    table = {**TABLE, "slots": {"accessory.ring": {**slot, "most": 30.0}}}
    assert estimate(ring(life(150)), table).price_ex == pytest.approx(30.0)
    assert estimate(ring(life(50)), table).price_ex == pytest.approx(20.0)


def test_only_a_rare_on_a_measured_slot_has_an_estimate():
    assert estimate(ring(life(50), rarity="Magic"), TABLE) is None
    bow = itemtext.parse((FIXTURES / "RareItem.txt").read_text())
    assert category_for(bow) not in TABLE["slots"]
    assert estimate(bow, TABLE) is None


def test_crafted_mods_are_counted_and_still_searched_as_explicits():
    item = ring(life(50, " (crafted)"))
    assert item["craftedMods"] == item["explicitMods"] == ["+50 to maximum Life"]
    assert features(item)[1]["crafted"] == 1.0


@pytest.mark.parametrize("source", ["low", "mods"])
def test_waiting_longer_allows_a_higher_ask(source):
    asks = [ask_for(days, 100.0, source, TABLE) for days in (3, 7, 14)]
    assert asks == sorted(set(asks))
    base, per_doubling, per_age = TABLE["sale"][source]["rate"]
    slope = 1 + per_age
    rate = math.exp(base + per_doubling * math.log2(asks[1] / 100.0)
                    - per_age * math.log(24.0))
    assert 1 - math.exp(-rate * 168 ** slope / slope) == pytest.approx(0.5)


def test_no_ask_passes_what_the_tracked_listings_reach():
    assert ask_for(365, 100.0, "low", TABLE) == pytest.approx(800.0)
    assert ask_for(365, 100.0, "mods", TABLE) == pytest.approx(1600.0)


def test_a_table_without_a_sale_curve_suggests_no_ask():
    bare = {"slots": {}}
    assert ask_for(7, 100.0, "low", bare) is None
    assert week_range(100.0, "low", bare) is None


def test_the_shipped_curves_ask_more_than_the_cheapest_listing():
    """What the tracked sales say: about twice the cheapest comparable for
    three days, four times for a week, and never past eight."""
    asks = [ask_for(days, 100.0, "low") for days in (3, 7, 14)]
    assert asks == [pytest.approx(204, abs=2), pytest.approx(433, abs=3),
                    pytest.approx(800, abs=1)]
    assert [ask_for(days, 100.0, "mods") for days in (3, 7, 14)] == [
        pytest.approx(59, abs=2), pytest.approx(194, abs=3), pytest.approx(515, abs=5)]
    for source in ("low", "mods"):
        low, high = week_range(100.0, source)
        assert low < ask_for(7, 100.0, source) < high


def test_the_shipped_tables_price_every_fixture_rare_they_cover():
    """The real file: every figure finite, every slot a category sox asks for."""
    table = load_worth()
    covered = 0
    for path in sorted(FIXTURES.glob("*.txt")):
        worth = estimate(itemtext.parse(path.read_text()))
        if worth is not None:
            covered += 1
            assert 1 < worth.price_ex < 1e6, path.name
    assert covered >= 3
    for slot, row in table["slots"].items():
        assert row["miss"] > 1.0 and row["items"] >= 150, slot
        # A roll is divided by it. A penalty on enemies is typically negative.
        assert all(typical != 0 for _, _, typical in row["mods"].values()), slot


def test_no_figure_stands_for_half_a_mod():
    """A mod printed over two lines is read as one. A table fitted while each
    line was read by itself has two figures that no item can claim."""
    path = Path(__file__).parent / "fixtures" / "trade2_stats.json.gz"
    with gzip.open(path, "rt") as file:
        texts = [e["text"] for g in json.load(file)["result"] for e in g["entries"]]
    halves = {normalize_mod(line) for text in texts if "\n" in text for line in text.split("\n")}
    halves -= {normalize_mod(text) for text in texts}
    assert len(halves) > 50
    assert [(slot, key) for slot, row in load_worth()["slots"].items()
            for key in row["mods"] if key in halves] == []


def test_a_jewels_only_tier_is_not_a_tier_1_roll():
    mod = '{ Prefix Modifier "Acrid" (Tier: 1) }\n12% increased Attack Damage\n'
    text = "Item Class: {}\nRarity: Rare\nDoom Spark\n{}\n--------\nItem Level: 80\n--------\n"
    assert features(itemtext.parse(text.format("Rings", "Gold Ring") + mod))[1]["tier 1"] == 1
    assert features(itemtext.parse(text.format("Jewels", "Emerald") + mod))[1]["tier 1"] == 0


@pytest.mark.parametrize("base", ["Tawhoan Tower Shield", "Sigil Crest Shield", "Grand Targe"])
def test_each_kind_of_shield_is_priced_by_its_mods(base):
    """The mod is one whose worth is settled on all three; life is not."""
    def price(*mods: str) -> float:
        return estimate(itemtext.parse(
            f"Item Class: Shields\nRarity: Rare\nDoom Ward\n{base}\n"
            "--------\nItem Level: 81\n--------\n" + "".join(mods))).price_ex

    armour = "{{ Suffix Modifier }}\n+{}% of Armour also applies to Elemental Damage\n"
    assert 0.1 < price() < price(armour.format(20)) < price(armour.format(45))
