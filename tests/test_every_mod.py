"""Every mod on the trade site's own list is asked for under its own id, or the
report says it is left out. None is asked for as something else, or dropped
without a word, as crit on weapons was until 2027-01-01.
"""

import gzip
import json
import re
from pathlib import Path

import pytest

from sox import itemtext
from sox.valuation.allowlists import load_mods
from sox.valuation.candidates import unsearched_rows
from sox.valuation.mods import build_index, unlisted_mods
from sox.valuation.query import build_query
from sox.valuation.tagging import NOT_PLAYER_GEAR

STATS = json.load(gzip.open(
    Path(__file__).parent / "fixtures" / "trade2_stats.json.gz", "rt"))
GROUPS = {g["id"]: g["entries"] for g in STATS["result"]}
LISTED = load_mods()
INDEX = build_index(LISTED + unlisted_mods(STATS, LISTED))
# A slot for each side of a wording the site has twice: worn, armour's, weapon's.
SLOTS = [("Rings", "Ruby Ring", "accessory.ring"), ("Gloves", "Rawhide Gloves", "armour.gloves"),
         ("Quarterstaves", "Long Quarterstaff", "weapon.warstaff")]
# What the site adds to a wording to tell two stats apart, and no item prints.
KIND = re.compile(r" \((?:Local|Global|Jewel|Charm|Flask)\)$")
# Read elsewhere, each with tests of its own: a skill, a notable, the uses left.
ELSEWHERE = re.compile(r"^Grants Skill: |^Allocates |use remaining$|Forgemark")


def printed(entry: dict) -> str:
    """The mod as an item has it: a number where the site has "#", over as
    many lines as the site has."""
    numbers = iter(range(7, 99, 4))
    return re.sub("#", lambda _: str(next(numbers)),
                  KIND.sub("", entry["text"].strip()))


def asked(text: str, slot: tuple[str, str, str], rarity: str) -> tuple[dict, set[str]]:
    item_class, base, category = slot
    item = itemtext.parse(
        f"Item Class: {item_class}\nRarity: {rarity}\nDoom Bite\n{base}\n--------\n"
        f"Item Level: 80\n--------\n{text}\n")
    stats = build_query(item, category, INDEX, {})["query"]["stats"]
    return item, {f["id"] for group in stats for f in group["filters"]}


@pytest.mark.parametrize("rarity", ["Rare", "Unique"])
@pytest.mark.parametrize("group", ["explicit", "implicit", "enchant"])
def test_every_mod_is_asked_for_as_itself_or_said_to_be_left_out(group, rarity):
    wrong, silent = [], []
    for entry in GROUPS[group]:
        text = printed(entry)
        if NOT_PLAYER_GEAR.search(text) or ELSEWHERE.search(entry["text"]):
            continue
        line, every = text if group == "explicit" else f"{text} ({group})", set()
        for slot in SLOTS:
            item, ids = asked(line, slot, rarity)
            every |= ids
            if entry["id"] in ids or any(i.startswith("pseudo.") for i in ids):
                break
            # Only what a base gives by itself may be left out, and said so.
            if not ids and (group != "implicit" or not unsearched_rows(item, INDEX, {})):
                silent.append(text)
                break
        else:
            if every:
                wrong.append((entry["id"], text, sorted(every)))
    assert wrong == []
    assert silent == []


LISTED_AS = json.loads(gzip.decompress(
    (Path(__file__).parent / "fixtures" / "listed_ids.json.gz").read_bytes()))


@pytest.mark.parametrize("group", ["explicit", "implicit", "enchant"])
def test_a_listed_mod_passes_the_search_made_from_it(group):
    """One printed line of every mod on every slot, over 19,100 listings, with
    the id and the number the site files it under there. A search the line
    itself fails can only find other items."""
    failed = []
    for category, groups in LISTED_AS.items():
        for text, (ids, (line, filed)) in groups.get(group, {}).items():
            if NOT_PLAYER_GEAR.search(line):
                continue
            item = {"rarity": "unique", "name": "x", "baseType": "y", f"{group}Mods": [line]}
            stats = build_query(item, category, INDEX, {})["query"]["stats"]
            for filters in (g["filters"] for g in stats if g["filters"]):
                if filters[0]["id"].startswith("pseudo."):
                    continue    # a total, with tests of its own
                own = [f for f in filters if f["id"] in ids]
                value = own[0]["value"] if own else {}
                if not own or filed is not None and not (
                        value.get("min", filed) <= filed + 0.02
                        and filed - 0.02 <= value.get("max", filed)):
                    failed.append((category, line, ids, filed, filters))
    assert failed == []


def test_what_a_corruption_alone_gives_is_asked_of_nothing_else():
    """The site has "Immune to Maim" under the enchant id only."""
    jewel = {"rarity": "rare", "name": "x", "baseType": "y", "itemClass": "Jewels"}
    for field, ids in [("enchantMods", ["enchant.stat_3429557654"]), ("explicitMods", [])]:
        item = jewel | {field: ["Immune to Maim"]}
        stats = build_query(item, "jewel", INDEX, {})["query"]["stats"]
        assert [f["id"] for g in stats for f in g["filters"]] == ids


def test_a_mod_with_its_minus_in_the_wording_is_filed_without_it():
    text = "-0.3 seconds to base Energy Shield Recharge delay"
    amulet = {"rarity": "unique", "name": "x", "baseType": "y", "explicitMods": [text]}
    stats = build_query(amulet, "accessory.amulet", INDEX, {})["query"]["stats"]
    assert [f["value"] for g in stats for f in g["filters"]] == [{"min": 0.3}]
