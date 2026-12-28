"""An item's defence totals: the floor to search at, and a listing's own.

Both sides are stripped of socketed runes and filed at 20% quality, so the
two numbers being compared measure the same thing.
"""

from __future__ import annotations

import re

from sox.valuation.classify import ItemClass, classify
from sox.valuation.damage import rune_free_dps
from sox.valuation.properties import (
    clean_markup,
    filed_at_baseline_quality,
    listing_texts,
    property_number,
)
from sox.valuation.rolls import parse_values

# Clipboard property name -> (equipment_filters id, regex matching the flat
# mods that feed it). Verified against /api/trade2/data/filters.
#
# Local defences are searched HERE, not as stats. The displayed total already
# includes every flat and percent modifier on the item, so the total is the
# honest measure of the item and needs no stat filter beside it.
#
# damage, aps and crit are deliberately absent: a weapon's damage is
# dominated by its base and quality, so constraining it excludes comparable
# items for no gain. rune_sockets is not in this table — it is not a
# defence read off a property total — but it IS sent, from socket_count.
# property -> (filter id, flat-mod pattern, percent-mod pattern)
# The percent patterns must catch hybrid mods wherever the defence sits in the
# list. "increased Evasion and Energy Shield" ends on Energy Shield, so an
# Evasion pattern anchored to the end of the line missed it entirely — that
# mod adjusted the ES total and left Evasion untouched on the same item.
# The lookaheads keep the recharge and armour-break stats out, which is what
# the end-anchor used to do.
DEFENCE_PROPERTIES = {
    "Energy Shield": ("es", re.compile(r"to maximum Energy Shield$", re.I),
                      re.compile(r"increased\b.*\bEnergy Shield\b"
                                 r"(?!\s*(Recharge|Regeneration))", re.I)),
    "Armour": ("ar", re.compile(r"to Armour$", re.I),
               re.compile(r"increased\b.*\bArmour\b(?!\s*Break)", re.I)),
    "Evasion Rating": ("ev", re.compile(r"to Evasion Rating$", re.I),
                       re.compile(r"increased\b.*\bEvasion\b", re.I)),
    "Evasion": ("ev", re.compile(r"to Evasion Rating$", re.I),
                re.compile(r"increased\b.*\bEvasion\b", re.I)),
    "Runic Ward": ("ward", re.compile(r"to maximum Runic Ward$", re.I),
                   re.compile(r"increased maximum Runic Ward$", re.I)),
    "Spirit": ("spirit", re.compile(r"to Spirit$", re.I),
               re.compile(r"increased Spirit$", re.I)),
    "Block chance": ("block", re.compile(r"(?!)", re.I),
                     re.compile(r"increased Block chance$", re.I)),
}

# Only the three, and it was measured rather than assumed. `extended` reports
# ar, es and ev and nothing else: a sceptre's block carries no derived value
# at all, and `spirit` pinned to exactly 100 returns sceptres SHOWING 100 at
# +10%, +11%, +12%, +13% and +14% quality alike — a filed filter would have
# excluded every one of them. Spirit, Runic Ward and Block chance are compared
# at face value.
QUALITY_SCALED = ("ar", "es", "ev")


def at_baseline_quality(value: float, item: dict, property_name: str) -> float:
    """The same, for the defences the filters are known to normalise."""
    filter_id = (DEFENCE_PROPERTIES.get(property_name) or (None,))[0]
    if filter_id not in QUALITY_SCALED:
        return value
    return filed_at_baseline_quality(value, item)


def equipment_minimum(item: dict, property_name: str, flat, percent) -> int | None:
    """The item's total for this defence, normalised to its worst rolls.

    An item showing 485 Evasion whose "+145 to Evasion Rating" could have
    rolled as low as 117 is really a 457-Evasion item that got lucky. Asking
    for 485 would exclude the identical item with a worse roll, which is
    exactly a comparable.

    NOT for uniques. Every copy carries the same mods, so the roll is the only
    thing separating them and is precisely what is being priced. Rebuilding a
    Forgotten Warden's (200-300)% hybrid at 200% turned 414 Energy Shield into
    312 and 1355 Evasion into 1021 — a search for the worst copy of the item
    in hand.

    Flat mods subtract directly; percent mods are multiplicative on the base,
    so the base is recovered first and rebuilt at the minimum rolls:

        base      = total / (1 + pct_actual) - flat_actual
        minimum   = (base + flat_min) * (1 + pct_min)
    """
    total = property_number(item, property_name)
    if total is None:
        return None

    ranges = item.get("modRanges") or {}
    rune_texts = set(item.get("runeMods") or [])

    # Everything contributing to the displayed total, including runes...
    flat_actual = pct_actual = 0.0
    # ...but only the item's OWN mods are kept, so a socketed rune's bonus is
    # removed rather than searched for.
    flat_min = pct_min = 0.0
    keep_rolls = classify(item) is ItemClass.UNIQUE
    for text, (actual, low, _high) in ranges.items():
        kept = actual if keep_rolls else low
        if flat.search(text):
            flat_actual += actual
            if text not in rune_texts:
                flat_min += kept
        elif percent.search(text):
            pct_actual += actual
            if text not in rune_texts:
                pct_min += kept
    for text in rune_texts:
        # A rune without a reported range still inflates the total.
        if text in ranges:
            continue
        values = parse_values(text)
        if not values:
            continue
        if flat.search(text):
            flat_actual += values[0]
        elif percent.search(text):
            pct_actual += values[0]

    base = total / (1 + pct_actual / 100) - flat_actual
    minimum = (base + flat_min) * (1 + pct_min / 100)
    return max(int(round(at_baseline_quality(minimum, item, property_name))), 1)


def rune_free_defence(item: dict, property_name: str, flat, percent) -> float | None:
    """A listed item's defence total with its socketed runes removed.

    A listing can clear our floor purely on runes the buyer supplies
    themselves, and it is then not a comparable at all — it is a worse item
    wearing our defences. Live, the cheapest match for a 1294-Evasion
    Forgotten Warden showed 1376 and was 1260 once its rune came off.

        total = (base + flat_own + flat_rune) * (1 + pct_own + pct_rune)
        want  = (total / (1 + pct_own + pct_rune) - flat_rune) * (1 + pct_own)
    """
    total = None
    for prop in item.get("properties") or []:
        if clean_markup(prop.get("name", "")) != property_name:
            continue
        values = prop.get("values") or []
        if values and values[0]:
            try:
                total = float(str(values[0][0]).split()[0].rstrip("%"))
            except (ValueError, IndexError):
                return None
    if total is None:
        return None

    rune_texts = listing_texts(item, "runeMods")
    own_texts = sum((listing_texts(item, k) for k in
                     ("explicitMods", "implicitMods", "enchantMods")), [])

    def totals(texts):
        flat_sum = pct_sum = 0.0
        for text in texts:
            values = parse_values(text)
            if not values:
                continue
            if flat.search(text):
                flat_sum += values[0]
            elif percent.search(text):
                pct_sum += values[0]
        return flat_sum, pct_sum

    flat_rune, pct_rune = totals(rune_texts)
    _flat_own, pct_own = totals(own_texts)

    base = total / (1 + (pct_own + pct_rune) / 100) - flat_rune
    # Filed as the filter files it, so the two numbers being compared are the
    # same measurement of the same thing.
    return at_baseline_quality(max(base * (1 + pct_own / 100), 0.0), item,
                               property_name)


def meets_without_runes(item: dict, required: dict) -> bool:
    """Whether a listing still clears every floor without its runes.

    Covers DPS as well as the defences: a weapon reaching our damage only
    because of a socketed rune is a worse weapon wearing our numbers.
    """
    # Nothing to take off, and the search already applied every floor: an
    # item with no runes cannot be rune-inflated. Recomputing it here only
    # created a second chance to disagree with the API, and it took it.
    if not item.get("runeMods"):
        return True

    by_id = {fid: (name, flat, pct)
             for name, (fid, flat, pct) in DEFENCE_PROPERTIES.items()}
    for filter_id, bound in (required or {}).items():
        minimum = (bound or {}).get("min")
        if minimum is None:
            continue
        if filter_id == "dps":
            actual = rune_free_dps(item)
        else:
            spec = by_id.get(filter_id)
            if spec is None:
                continue
            actual = rune_free_defence(item, spec[0], spec[1], spec[2])
        if actual is not None and actual < minimum:
            return False
    return True


# The item's own defence type is itself an archetype. A recharge-rate mod on
# an Energy Shield chest serves the same buyer the base does; the same mod on
# a ring serves nobody in particular. Seeding the coherence count with what
# the item IS lets its defensive mods cluster with it.
DEFENCE_TAG_BY_PROPERTY = {
    "Energy Shield": "es",
    "Armour": "armour",
    "Evasion Rating": "evasion",
    "Evasion": "evasion",
}


def defence_seed(item: dict) -> dict[str, int]:
    """One coherence vote per defence the item actually provides."""
    seed: dict[str, int] = {}
    for prop_name, tag in DEFENCE_TAG_BY_PROPERTY.items():
        if property_number(item, prop_name):
            seed[tag] = 1
    # Deliberately NOT seeding the umbrella "defence" tag. Nearly every
    # defensive mod carries it, so seeding it lets the catch-all outvote the
    # specific archetype and report "defence" for an item that is plainly an
    # armour item.
    return seed
