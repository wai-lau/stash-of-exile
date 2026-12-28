"""The totals the trade site adds up for us, such as life or resistance.
"""

from __future__ import annotations

import re

from sox.valuation.allowlists import ModEntry
from sox.valuation.defences import defence_seed
from sox.valuation.mods import coherence_keys, dominant_archetype, match_mod, matched
from sox.valuation.rolls import parse_values
from sox.valuation.stat_filters import searchable_mods

# Stats GGG aggregates for us. Searching the TOTAL is strictly better than
# searching one mod: an item carrying fire resistance on both a fire roll and
# an all-elemental roll satisfies a buyer looking for fire resistance, and a
# single-mod filter misses it. Measured on helmets: single-mod fire res >= 60
# returns 871 listings, the pseudo total returns 2,128.
#
# Each entry lists the mod patterns that feed the total. Values are taken at
# each mod's MINIMUM roll, for the same reason the equipment filters are —
# the identical item with worse rolls is still a comparable.
# (pseudo id, [(mod pattern, how many times it counts toward the total)])
#
# The ELEMENTAL total, not per-element totals. Demanding a distribution is far
# stricter than demanding the same sum: fire>=70 AND cold>=40 AND light>=40
# returns 0 listings while total elemental >= 150 returns 26. Buyers want
# total resistance, not particular elements. Chaos stays separate because it
# is a distinct need, not interchangeable with the elements.
#
# "+18% to all Elemental Resistances" adds 18 to each of the three, so it
# counts three times toward the elemental total.
#
# Anchored on the roll: a total is the item's OWN lines, and those open
# with the number. A line that opens with its subject is that subject's —
# "Minions have +25% to all Elemental Resistances" was summed three times
# into a Ruby Ring's elemental total, 89 with the implicit, and the ring
# was priced as an 89-resistance minion ring at 40 divine.
PSEUDO_TOTALS = [
    ("pseudo.pseudo_total_life", [(re.compile(r"^[+-]?\d+ to maximum Life$", re.I), 1)]),
    ("pseudo.pseudo_total_mana", [(re.compile(r"^[+-]?\d+ to maximum Mana$", re.I), 1)]),
    ("pseudo.pseudo_total_elemental_resistance",
     [(re.compile(r"^[+-]?\d+% to (Fire|Cold|Lightning) Resistance$", re.I), 1),
      (re.compile(r"^[+-]?\d+% to all Elemental Resistances$", re.I), 3)]),
    ("pseudo.pseudo_total_chaos_resistance",
     [(re.compile(r"^[+-]?\d+% to Chaos Resistance$", re.I), 1)]),
    ("pseudo.pseudo_total_strength",
     [(re.compile(r"^[+-]?\d+ to Strength$", re.I), 1),
      (re.compile(r"^[+-]?\d+ to all Attributes$", re.I), 1)]),
    ("pseudo.pseudo_total_dexterity",
     [(re.compile(r"^[+-]?\d+ to Dexterity$", re.I), 1),
      (re.compile(r"^[+-]?\d+ to all Attributes$", re.I), 1)]),
    ("pseudo.pseudo_total_intelligence",
     [(re.compile(r"^[+-]?\d+ to Intelligence$", re.I), 1),
      (re.compile(r"^[+-]?\d+ to all Attributes$", re.I), 1)]),
]


def pseudo_totals(item: dict, index=None) -> list[tuple[str, int, list[str]]]:
    """(pseudo id, floor total, contributing mod texts), most important first.

    Ranked by the heaviest contributing mod, then by how many mods feed the
    total — a total assembled from two mods describes the item better than
    one scraped from a single weak roll.
    """
    ranges = item.get("modRanges") or {}
    # Every source the ITEM owns counts toward a total — explicit, desecrated,
    # fractured, the base's implicit. Runes do not: their bonus leaves with the
    # rune. searchable_mods carries the implicits now; adding them again here
    # counted the base's implicit twice.
    mods = searchable_mods(item)

    out = []
    for pseudo_id, patterns in PSEUDO_TOTALS:
        total = 0.0
        used: list[str] = []
        for text in mods:
            multiplier = next((m for p, m in patterns if p.search(text)), 0)
            if not multiplier:
                continue
            values = parse_values(text)
            if not values:
                continue
            # Floor roll where the item reports one, else the value shown.
            floor = ranges.get(text, (values[0], values[0], values[0]))[1]
            total += floor * multiplier
            used.append(text)
        if total > 0:
            out.append((pseudo_id, int(round(total)), used))

    def rank(entry):
        _pid, _value, texts = entry
        weights = [0]
        if index is not None:
            weights += [e.weight for t in texts
                        if (e := match_mod(t, index)) is not None]
        return (-max(weights), -len(texts))

    out.sort(key=rank)
    return out


def ordered_pseudo_totals(
    item: dict, index: dict[str, ModEntry]
) -> tuple[list[tuple[str, int, list[str]]], list[tuple[str, int, list[str]]]]:
    """Every pseudo total, split into the ones that cohere and the rest.

    A stat GGG totals for us is searched as that total, always: two filters
    ANDed are STRICTER than the sum they add up to, so dropping a total and
    searching its mods individually narrows the search the pseudo exists to
    widen. +23% cold and +16% to all elemental is 71 total resistance and any
    distribution of it is a comparable; cold >= 23 AND all-elemental >= 16
    demands that exact pair.
    """
    dominant, _count = dominant_archetype(matched(searchable_mods(item), index),
                                          seed=defence_seed(item))
    cohering, other = [], []
    for pseudo_id, value, used in pseudo_totals(item, index):
        entries = [e for t in used if (e := match_mod(t, index)) is not None]
        if dominant is None or any(dominant in coherence_keys(e) for e in entries):
            cohering.append((pseudo_id, value, used))
        else:
            other.append((pseudo_id, value, used))
    return cohering, other


def pseudo_mod_texts(item: dict, index: dict[str, ModEntry]) -> list[str]:
    """Item mods the query adds up into a pseudo total instead of searching.

    They ARE searched — through the total — but not under their own stat id,
    and the breakdown has to say so or the row reads as a stat filter that is
    not in the query.
    """
    cohering, other = ordered_pseudo_totals(item, index)
    return [text for _id, _value, used in cohering + other for text in used]
