"""Mods the game prints over several lines, and the jewels that are nothing else."""

import gzip
import json
from pathlib import Path

import pytest

from sox import itemtext
from sox.scout import IndexEntry
from sox.valuation.allowlists import load_flags, load_mods, load_notables, load_split_mods, \
    load_uniques
from sox.valuation.candidates import should_search_unique
from sox.valuation.mods import build_index, match_mod, normalize_mod, unlisted_mods
from sox.valuation.query import build_query, explain_query
from sox.valuation.rolls import roll_percentiles_from_item
from sox.valuation.tagging import NOT_PLAYER_GEAR

STATS = json.loads(gzip.decompress(
    (Path(__file__).parent / "fixtures" / "trade2_stats.json.gz").read_bytes()))
MODS = build_index(load_mods() + unlisted_mods(STATS, load_mods()))
NOTABLES = load_notables()

ADORNED = ("112% increased Effect of Jewel Socket Passive Skills",
           "containing Corrupted Magic Jewels")
KEYSTONE = ("Passives in Radius of Blood Magic can be Allocated",
            "without being connected to your tree")
TIMELESS = ("Remembrancing 5012 songworthy deeds by the line of Vorana",
            "Passives in radius are Conquered by the Kalguur")
ABYSSAL = ("Glorifying the defilement of 5012 souls in tribute to Kurgal",
           "Passives in radius are Conquered by the Abyssals",
           "Desecration makes this item unstable")


def unique(*lines, name="The Adorned", base="Diamond", item_class="Jewels"):
    return itemtext.parse("\n".join((
        f"Item Class: {item_class}", "Rarity: Unique", name, base, "--------",
        "Item Level: 80", "--------", *lines)))


def stats_of(item, category="jewel"):
    return build_query(item, category, MODS, NOTABLES)["query"]["stats"][0]["filters"]


@pytest.mark.parametrize("lines", [ADORNED, KEYSTONE, TIMELESS, ABYSSAL])
@pytest.mark.parametrize("header", [(), ("{ Unique Modifier }",)])
def test_the_lines_of_one_mod_are_read_as_one(lines, header):
    assert unique(*header, *lines, "+10 to Strength")["explicitMods"] == [
        " ".join(lines), "+10 to Strength"]


def test_the_range_of_a_split_mod_is_the_mods():
    item = unique("{ Unique Modifier }", ADORNED[0].replace("112", "112(0-150)"), ADORNED[1])
    assert item["modRanges"] == {" ".join(ADORNED): (112, 0, 150)}


@pytest.mark.parametrize("first, second", [(" (rune)", ""), ("", " (rune)"),
                                           (" (rune)", " (rune)")])
def test_a_marker_on_any_line_is_the_mods(first, second):
    item = unique(ADORNED[0] + first, ADORNED[1] + second)
    assert item["runeMods"] == [" ".join(ADORNED)]
    assert item["explicitMods"] == []


def test_the_tag_for_what_cannot_be_scaled_is_no_part_of_it():
    item = unique(*(f"{line} — Unscalable Value" for line in KEYSTONE))
    assert item["explicitMods"] == [" ".join(KEYSTONE)]


def test_a_colon_at_the_end_of_a_line_makes_no_property_of_it():
    lines = ("Alternating every 5 seconds:", "Take 10% more Damage from Hits",
             "Take 10% more Damage over time")
    item = unique("Has 3 Charm Slots", *lines)
    assert item["explicitMods"] == ["Has 3 Charm Slots", " ".join(lines)]
    assert item["properties"] == []


def test_a_line_without_the_rest_of_its_mod_stands_alone():
    rarity = "15% increased Rarity of Items found"
    assert unique(rarity, "+10 to Strength")["explicitMods"] == [rarity, "+10 to Strength"]
    # Two lines of three, and at the very end of the section.
    assert unique(*ABYSSAL[:2])["explicitMods"][0] == ABYSSAL[0]


def test_every_split_mod_of_the_sites_table_is_found_again():
    flags = {normalize_mod(text) for text in load_flags()["explicit"]}
    explicit = {normalize_mod(e["text"]) for g in STATS["result"] if g["id"] == "explicit"
                for e in g["entries"]}
    for lines in load_split_mods():
        printed = [line.replace("#", "7") for line in lines]
        text = " ".join(printed)
        assert text in unique(*printed)["explicitMods"]
        if normalize_mod(text) in explicit - flags and not NOT_PLAYER_GEAR.search(text):
            assert match_mod(text, MODS) is not None, text


def test_no_split_mod_is_the_start_of_another():
    mods = {tuple(lines) for lines in load_split_mods()}
    assert not [m for m in mods for size in range(1, len(m)) if m[:size] in mods]


def test_a_split_mod_is_searched_at_its_roll():
    assert stats_of(unique(*ADORNED)) == [
        {"id": "explicit.stat_461663422", "value": {"min": 112}}]


def test_a_keystone_jewel_is_searched_by_its_keystone():
    assert stats_of(unique(*KEYSTONE, name="From Nothing")) == [
        {"id": "explicit.stat_2422708892|51749", "value": {}}]


def test_a_timeless_jewel_is_searched_by_its_line_and_not_its_number():
    item = unique(*TIMELESS, name="Heroic Tragedy", base="Timeless Jewel")
    assert stats_of(item) == [{"id": "explicit.stat_3418580811|21", "value": {}}]
    assert explain_query(item, MODS, NOTABLES)[1] == " ".join(TIMELESS).replace("5012", "#")


@pytest.mark.parametrize("lines", [KEYSTONE, TIMELESS, ABYSSAL])
def test_one_index_price_for_many_jewels_is_no_price(lines):
    text = " ".join(lines)
    entry = IndexEntry("x", 10.0, 9000, {"explicit_mods": [text]})
    assert should_search_unique({"explicitMods": [text]}, entry, load_uniques()) == "one-of-many"


def test_the_number_of_a_timeless_jewel_is_no_roll():
    assert roll_percentiles_from_item(
        {"modRanges": {" ".join(TIMELESS): (7900, 100, 8000)}}) == []
