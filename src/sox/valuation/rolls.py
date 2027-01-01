"""Roll ranges and how good a copy is within them.

This is what makes a unique's index price usable. The index reports one
number, which for a wide-rolling unique is the floor: Ventor's Gamble indexes
at ~7ex across 26,747 listings while a good one sells for many Divine.
"""

from __future__ import annotations

import re

RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
# Signed. "-30% to all Elemental Resistances" read as 30 is the opposite
# claim about the item, and a search built on it asks for what no copy has.
NUMBER = re.compile(r"(-?\d+(?:\.\d+)?)")

MOD_KEYS = ("explicit_mods", "implicit_mods")

# What a buyer wants less of. "Reduced" of anything else is a drawback.
WANTED_LESS = re.compile(
    r"% reduced (?=.*(charges (?:per use|used)|merchant prices| on you$|penalty))", re.I)
REDUCED = re.compile(r"% (?:reduced|less|slower)\b", re.I)
# Not worded as a reduction, and still the lowest number is the best copy.
LOW_IS_BEST = re.compile(
    r"^you take |bypasses energy shield|^\D*once every|seconds to cooldown"
    r"|increased (?:.* )?charges (?:per use|used)|costs .*increased tribute", re.I)
# A timeless jewel's number picks which tree it makes: no copy has more of it.
SEED = re.compile(r"songworthy deeds by the line of|souls in tribute to", re.I)
# The one implicit asked for as rolled, and not from the bottom of its range.
CHARM_SLOTS = re.compile(r"^Has \d Charm Slots?$")


def _percentile(text: str, value: float, lo: float, hi: float) -> float | None:
    """How far up its range a roll sits, 1.0 being the copy a buyer wants.

    A "reduced" mod is filed as minus an increase, and its range keeps that
    sign: the index writes "(-15--10)% reduced Attack Speed" and the game
    "13(15-10)% reduced Attack Speed", both for a roll of -13. The best copy
    is the one nearest zero, unless the buyer wants the reduction. A few mods
    are a drawback however they are worded: "You take 30% of damage from
    Blocked Hits" is best at its lowest.
    """
    if SEED.search(text):
        return None
    turned = False
    if REDUCED.search(text):
        # Both ends below zero is the index's own sign, in either order.
        if hi < lo and lo > 0:
            value, lo, hi, turned = -value, -lo, -hi, True
        elif min(lo, hi) < 0:
            value, turned = -value, True
    lo, hi = min(lo, hi), max(lo, hi)
    if hi == lo:
        return None
    share = min(max((value - lo) / (hi - lo), 0.0), 1.0)
    lowest = turned and WANTED_LESS.search(text) or LOW_IS_BEST.search(text)
    return 1.0 - share if lowest else share


def parse_ranges(mod_text: str) -> list[tuple[float, float]]:
    return [(float(lo), float(hi)) for lo, hi in RANGE.findall(mod_text)]


def parse_values(mod_text: str) -> list[float]:
    return [float(n) for n in NUMBER.findall(mod_text)]


# A range like "(70-100)" and a rolled "76" must reduce to the same shape so
# a mod can be matched to its template by text. The index leaves the decimals of
# one copy's roll behind the range: "(2-4).7 Life Regeneration per second".
_RANGE_TOKEN = re.compile(r"\(\s*-?\d+(?:\.\d+)?\s*-\s*-?\d+(?:\.\d+)?\s*\)(?:\.\d+)?")
_NUMBER_TOKEN = re.compile(r"-?\d+(?:\.\d+)?")


def _shape(text: str) -> str:
    """Mod text with every number and range collapsed, for template matching.

    Sign and wording go too: a mod that rolls from -25 to 25 has one template
    and reads "increased" on one copy, "reduced" on the next.
    """
    text = _RANGE_TOKEN.sub("#", text)
    text = _NUMBER_TOKEN.sub("#", text).replace("+#", "#")
    text = text.casefold().replace("#% reduced ", "#% increased ")
    return re.sub(r"\s+", " ", text).strip()


def roll_percentiles(item_mods: list[str], metadata: dict) -> list[float]:
    """Our percentile within each range the item can roll, one per mod.

    Matched by mod TEXT, not by position. Zipping the two lists in order
    silently misaligns whenever our copy carries a mod the index template does
    not — a corruption enhancement, an enchant — and then compares every roll
    against the wrong range. A twice-corrupted Forgotten Warden scored its
    Dexterity against the Evasion range that way.

    The mean also hides the copy that matters: a unique whose one
    build-defining roll is near-perfect and whose filler rolls are poor
    averages out to mediocre, while the market prices it on the roll people
    actually buy it for.
    """
    templates: dict[str, list[tuple[float, float]]] = {}
    for key in MOD_KEYS:
        for mod in metadata.get(key) or []:
            # A copied item is read line by line, so a mod of two lines is too.
            for line in str(mod).splitlines():
                ranges = parse_ranges(line)
                if ranges:
                    templates.setdefault(_shape(line), []).append(ranges[0])

    percentiles = []
    for text in item_mods:
        spans = templates.get(_shape(text))
        values = parse_values(text)
        if not spans or not values:
            continue
        share = _percentile(text, values[0], *spans.pop(0))
        if share is not None:
            percentiles.append(share)
    return percentiles


def roll_score(item_mods: list[str], metadata: dict) -> float | None:
    """Mean percentile of our values within the ranges the item can roll."""
    percentiles = roll_percentiles(item_mods, metadata)
    if not percentiles:
        return None
    return sum(percentiles) / len(percentiles)


def roll_percentiles_from_item(item: dict) -> list[float]:
    """Percentiles from the item's OWN advanced descriptions.

    Exact where the index template is approximate: the ranges come from the
    same line as the roll, so nothing can misalign.
    """
    shares = (_percentile(text, *span)
              for text, span in (item.get("modRanges") or {}).items())
    return [share for share in shares if share is not None]


def roll_score_from_item(item: dict) -> float | None:
    """Roll score using the item's OWN advanced descriptions.

    PoE2 inlines `actual(min-max)` when Advanced Item Descriptions is on, so
    a rare can be roll-scored without any index lookup at all.
    """
    percentiles = roll_percentiles_from_item(item)
    if not percentiles:
        return None
    return sum(percentiles) / len(percentiles)
