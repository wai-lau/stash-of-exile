"""Which lines of an item can be a stat filter, under which id, at what number.
"""

from __future__ import annotations

import re
from functools import lru_cache

from sox.valuation.allowlists import ModEntry, load_flags, load_skills
from sox.valuation.categories import category_for
from sox.valuation.classify import ItemClass, Rarity, classify, rarity_of
from sox.valuation.mods import match_mod, normalize_mod
from sox.valuation.rolls import parse_values

# Where a defence belongs to the item itself and takes the LOCAL stat id. A
# quiver or a weapon has none of its own: under the local id 0 of 8,706
# Rearguards and 0 of 7,196 Daevata's Winds matched (2027-01-01).
ARMOUR, QUIVER = "armour.", "armour.quiver"
# These belong to a weapon only. The same words on gloves, a helmet or a quiver
# are for whatever its wearer hits with: 272 of 272 listings, 2027-01-01.
WEAPON_LOCAL = {
    "explicit.stat_210067635",     # increased Attack Speed
    "explicit.stat_691932474",     # to Accuracy Rating
    "explicit.stat_2375316951",    # increased Critical Hit Chance
}


def regroup(ids: tuple[str, ...], group: str) -> tuple[str, ...]:
    """The same numeric stats, read from another group's table.

    Group and stat id are independent: `explicit.stat_1315743832` and
    `enchant.stat_1315743832` are the same stat sourced two ways, and asking
    the wrong one returns nothing rather than erroring. The allowlist resolves
    every id from the explicit table, so a mod that reached the item by
    another route has to be re-pointed. Not a fractured, crafted or desecrated
    one: the explicit id finds those too (12 of 12 searches, 2027-01-01).
    """
    return tuple(f"{group}.{i.split('.', 1)[-1]}" for i in ids)


RELIC = "sanctum.relic"
# A Test of Will Barya holds what its owner's relics gave it.
RELIC_MODS = (RELIC, "map.barya")


# Wordings the site files under several ids, and the slots whose listings carry
# only this one: over 11,959 listings, 2026-12-30, the others came up once.
# Asked for by all its ids a mod costs three more of COMPLEXITY_LIMIT.
SLOT_IDS = {
    "explicit.stat_3981240776": ("accessory.", "armour.", "weapon.spear"),   # to Spirit
    "explicit.stat_1416406066": ("armour.chest", "weapon.warstaff"),  # increased Spirit
    "explicit.stat_1379411836": ("accessory.",),                      # to all Attributes
    "explicit.stat_2897413282": ("armour.", "weapon."),
    "explicit.stat_586295982": ("weapon.wand",),                      # more Spell Damage
    "explicit.stat_3217704906": ("armour.focus", "armour.shield"),
    "explicit.stat_1604736568": ("jewel", "accessory."),              # Mana on Kill
}


def stat_ids_for(entry: ModEntry, category: str) -> tuple[str, ...]:
    """The ids to search, choosing the local twin where the item provides it.

    "+145 to Evasion Rating" reads identically on a helmet and an amulet, but
    they are different stats to the trade API. Searching the global id for a
    helmet mod matches nothing. A relic's mods have a table of their own, and
    there is nothing to ask for one of them on any other item.
    """
    if category in RELIC_MODS:
        return entry.relic_ids
    own = (category.startswith("weapon.") if WEAPON_LOCAL.intersection(entry.local_ids)
           else category.startswith(ARMOUR) and category != QUIVER)
    if entry.local_ids and own:
        return entry.local_ids
    ids = tuple(entry.ids)
    if len(ids) > 1:
        for stat_id in ids:
            if category.startswith(SLOT_IDS.get(stat_id, ())):
                return (stat_id,)
    return ids


# "Adds 121 to 183 Cold Damage" is filtered by the AVERAGE of the two
# numbers, verified live: min=121 returns 29 results, min=152 (the average)
# returns 8. Passing the low roll asks for items at least as good as the
# BOTTOM of the range, which is not the same question.
# True of every mod with more than one number, a range or not. "Gain 4 Cold
# Surges or 6 Fire Surges" is filed as 5, and Facebreaker's "8 to 12 Physical
# damage, +3 to +4 per Boss's Face Broken" as 6.75 (live, 2027-01-01).
_SLOT = re.compile(r"#|\d+(?:\.\d+)?")


def rolled_values(entry_text: str, values: list[float]) -> list[float]:
    """The numbers of a mod that are rolls, without the ones its wording fixes.

    "Every 10 seconds, gain a random Shrine buff" holds no roll: asked for at
    10 or more, it matched 0 of the 9,851 weapons that carry it.
    """
    slots = _SLOT.findall(entry_text)
    if len(slots) != len(values):
        return values
    return [value for slot, value in zip(slots, values) if slot == "#"]


def filter_value(entry_text: str, values: list[float]) -> float | None:
    """The number the trade API compares this mod against, None for no roll."""
    values = rolled_values(entry_text, values)
    if "-#" in entry_text:      # the minus is in the wording, not in the number
        values = [abs(value) for value in values]
    return sum(values) / len(values) if values else None


def redoable_instills(item: dict) -> set[str]:
    """The "Allocates" lines the buyer could redo: an uncorrupted item's.

    An instill is filed under the enchant group. Corruption closes the
    socket, and then the instill is bought with the item.
    """
    if item.get("corrupted"):
        return set()
    return {text for text in item.get("enchantMods") or []
            if text.startswith("Allocates ")}


def searchable_mods(item: dict) -> list[str]:
    """Every mod that can go into a query, from every source.

    Rune mods are excluded: a socketed rune belongs to the socket, not the
    item. The buyer sockets their own, and the rune has its own price — so
    searching on its bonus prices an item the seller is not selling.

    Implicits ARE included. They occupy no affix slot, so they do not count
    against the room left to craft, but they are real stats on the item and a
    buyer filters on them like any other — 40 of the allowlisted mods can be
    rolled as an implicit.

    A waystone has none. Its mods are difficulty, and what they pay out is
    already summed into the tooltip totals the search rests on; as floors
    they ask for a HARDER stone — "Monster Elemental Resistances ≥ 30" —
    which is the wrong direction. Tablets keep theirs: a tablet's mods are
    its reward lines.

    A gem has none either. Its lines are its effect — "Supported Skills
    Crush targets they Hit for 8 seconds" — and every copy at a level says
    the same thing; no line of it is an affix a buyer filters on.
    """
    if category_for(item) == "map.waystone" or classify(item) is ItemClass.GEM:
        return []
    return (
        list(item.get("explicitMods") or [])
        + list(item.get("fracturedMods") or [])
        + list(item.get("desecratedMods") or [])
        + list(item.get("enchantMods") or [])
        + list(item.get("implicitMods") or [])
    )


# `Grants Skill: Level 20 Chaos Bolt`. The level is a rolled value and a real
# search axis — a buyer filtering for the skill will not take a lower level of
# it — so it is always searched at our level as the minimum.
GRANTED_SKILL = re.compile(r"^Level (\d+) (.+)$")


@lru_cache(maxsize=1)
def _skill_ids() -> dict[str, tuple[str, ...]]:
    return {_fold(name): tuple(ids) for name, ids in load_skills().items()}


@lru_cache(maxsize=1)
def _flag_ids() -> dict[str, dict[str, str]]:
    return {group: {normalize_mod(text): ids for text, ids in entries.items()}
            for group, entries in load_flags().items()}


def flag_stat_ids(item: dict, text: str) -> tuple[str, ...] | None:
    """The stat ids for a mod that carries no number, or None.

    A flag has no roll to compare, so the ordinary path — match the
    allowlist, read the minimum off the item — has nothing to work with and
    drops it. That is right for gear, where a mod is worth something or it is
    not; it is wrong for a unique, where the flag is not a value on the item
    but the identity of it. Six Mastered Domain tablets share a name, a base
    and an index price of 1 exalted, and the Forest one sells for 55.

    An IMPLICIT flag is the identity of the BASE, so it searches at any
    rarity: a rare's search is deliberately not base-pinned, and "Grants 1
    additional Skill Slot" is what keeps an Unset Ring's comparables Unset
    Rings. The number in that wording is fixed text, not a roll, so the
    flag table is consulted before the value gate rather than behind it.
    """
    if text in (item.get("implicitMods") or []):
        return _flag_ids()["implicit"].get(normalize_mod(text))
    # What a corruption gave is no unique's identity, and has an id of its own.
    if (rarity_of(item) is not Rarity.UNIQUE or parse_values(text)
            or text in (item.get("enchantMods") or [])):
        return None
    return _flag_ids()["explicit"].get(normalize_mod(text))


def _fold(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def granted_skill_filter(item: dict) -> dict | None:
    """The item's granted skill, floored at the level it actually grants.

    Returns None for an unlevelled grant like a shield's `Grants Skill: Raise
    Shield`: that is intrinsic to every shield base, so it constrains nothing
    and carries no level to floor.
    """
    for prop in item.get("properties") or []:
        if prop.get("name") != "Grants Skill":
            continue
        values = prop.get("values") or []
        if not values or not values[0]:
            return None
        match = GRANTED_SKILL.match(str(values[0][0]).strip())
        if not match:
            return None
        ids = _skill_ids().get(_fold(match.group(2)))
        if not ids:
            return None
        level = int(match.group(1))
        if len(ids) == 1:
            return {"id": ids[0], "value": {"min": level}}
        # Two ids for one name, and the item text cannot say which. Corpsewade
        # Iron Greaves grants the TRIGGERED Decompose, so asking for
        # skill.corpse_cloud alone matched 0 of the 1,806 listings that exist
        # and the boots were reported as having no comparable listing at all.
        return {
            "type": "count",
            "value": {"min": 1},
            "filters": [{"id": stat_id, "value": {"min": level}} for stat_id in ids],
        }
    return None


def searchable_implicits(item: dict, index) -> list[str]:
    """Implicits the search can actually use.

    An implicit occupies no affix slot, so it does not score and does not eat
    into the room left to craft — but it is a real stat a buyer filters on,
    and 40 of the allowlisted mods can be rolled as one.
    """
    out = []
    for text in item.get("implicitMods") or []:
        entry = match_mod(text, index)
        if entry is not None and entry.implicit_ids:
            out.append(text)
    return out


def granted_skill_text(item: dict) -> list[str]:
    """The granted-skill line as the item words it, when it is searched."""
    if granted_skill_filter(item) is None:
        return []
    for prop in item.get("properties") or []:
        if prop.get("name") == "Grants Skill":
            return [f"Grants Skill: {str(prop['values'][0][0]).strip()}"]
    return []
