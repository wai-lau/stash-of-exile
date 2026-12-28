"""A weapon's damage per second, with its socketed runes taken back out.
"""

from __future__ import annotations

import re

from sox.valuation.properties import (
    filed_at_baseline_quality,
    listing_texts,
    property_text,
    property_texts,
)
from sox.valuation.rolls import parse_values

# Weapons state each damage type as a range and a rate: "Physical Damage:
# 74-231", "Lightning Damage: 10-273 (lightning)", "Attacks per Second: 1.89".
# DPS is the axis a weapon is actually shopped on — a buyer compares numbers
# the tooltip already worked out, not the mods behind them.
DAMAGE_PROPERTIES = {
    "physical": ("Physical Damage",),
    "elemental": ("Fire Damage", "Cold Damage", "Lightning Damage"),
    "chaos": ("Chaos Damage",),
}
DAMAGE_RANGE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*-\s*(\d[\d,]*(?:\.\d+)?)")

# Weapon-local damage mods, which the tooltip has already folded into the
# damage ranges the DPS filters are computed from. "to Attacks" is the global
# form worn on a ring or gloves and is NOT local, so it stays a stat filter.
LOCAL_DAMAGE_MODS = (
    re.compile(r"^adds \d[\d.]* to \d[\d.]* "
               r"(physical|fire|cold|lightning|chaos) damage$", re.I),
    re.compile(r"^\d[\d.]*% increased physical damage$", re.I),
)


def _average_range(text: str | None) -> float:
    """The midpoint of "74-231", summed over every range on the line.

    The clipboard writes a weapon's two elemental types as one line —
    "Elemental Damage: 43-56, 2-27" — so reading the first range alone lost
    the second: 49.5 of the 64 the weapon actually adds.
    """
    if not text:
        return 0.0
    return sum((float(low.replace(",", "")) + float(high.replace(",", ""))) / 2
               for low, high in DAMAGE_RANGE.findall(text))


# Local damage mods: the tooltip has already folded these into the damage
# ranges DPS is computed from, so a rune's share must come back out the same
# way it went in. NOTHING matches the never-regex; elemental and chaos runes
# add flat damage and no weapon-local percent exists for them.
NEVER = re.compile(r"(?!)")
_FLAT = r"^adds \d[\d.,]* to \d[\d.,]* {} damage$"
PHYSICAL_DAMAGE = ("Physical Damage",)

# One elemental group, not three. A weapon with a single elemental type names
# it — "Fire Damage: 66-106" — and one with two stops: they become an
# "Elemental Damage" line carrying a range each. Reading only the named lines
# lost every multi-element weapon's elemental damage entirely, which is how
# exalting a lightning roll onto a fire mace DROPPED its dps floor and moved
# the search from 2,659 listings to 5,083 cheaper ones.
#
# The three share a flat pattern and have no weapon-local percent between
# them, so merging them changes nothing else. A weapon never prints both a
# named line and the combined one.
ELEMENTAL_DAMAGE = ("Fire Damage", "Cold Damage", "Lightning Damage",
                    "Elemental Damage")
RUNE_DAMAGE_TYPES = (
    (PHYSICAL_DAMAGE, re.compile(_FLAT.format("physical"), re.I),
     re.compile(r"^\d[\d.]*% increased physical damage$", re.I)),
    (ELEMENTAL_DAMAGE,
     re.compile(_FLAT.format("(?:fire|cold|lightning)"), re.I), NEVER),
    (("Chaos Damage",), re.compile(_FLAT.format("chaos"), re.I), NEVER),
)
ATTACK_SPEED_PCT = re.compile(r"^\d[\d.]*% increased attack speed$", re.I)


def _own_and_rune_totals(item: dict, flat: re.Pattern, percent: re.Pattern):
    """(flat_rune, pct_rune, pct_own) for one local damage axis.

    Flat rune adds are averaged, because the tooltip range they inflated is
    itself read as an average. The item's own flat adds are not needed: they
    stay, so they can sit inside the recovered base untouched.
    """
    def totals(texts):
        flat_sum = pct_sum = 0.0
        for text in texts:
            values = parse_values(text)
            if not values:
                continue
            if flat.search(text):
                flat_sum += (values[0] + values[1]) / 2 if len(values) > 1 else values[0]
            elif percent.search(text):
                pct_sum += values[0]
        return flat_sum, pct_sum

    flat_rune, pct_rune = totals(listing_texts(item, "runeMods"))
    own = sum((listing_texts(item, k)
               for k in ("explicitMods", "implicitMods", "enchantMods")), [])
    _flat_own, pct_own = totals(own)
    return flat_rune, pct_rune, pct_own


def _strip_runes(shown: float, flat_rune: float, pct_rune: float, pct_own: float) -> float:
    """The same algebra rune_free_defence uses, on a damage average.

        shown = (base + flat_own + flat_rune) * (1 + pct_own + pct_rune)
        want  = (shown / (1 + pct_own + pct_rune) - flat_rune) * (1 + pct_own)
    """
    if shown <= 0:
        return 0.0
    base = shown / (1 + (pct_own + pct_rune) / 100) - flat_rune
    return max(base * (1 + pct_own / 100), 0.0)


def rune_free_aps(item: dict) -> float:
    """Attacks per Second with any rune-granted attack speed removed."""
    shown = _average_range(property_text(item, "Attacks per Second"))
    if not shown:
        try:
            shown = float((property_text(item, "Attacks per Second") or "0").replace(",", ""))
        except ValueError:
            return 0.0
    _flat, pct_rune, pct_own = _own_and_rune_totals(item, NEVER, ATTACK_SPEED_PCT)
    return _strip_runes(shown, 0.0, pct_rune, pct_own)


def rune_free_dps(item: dict) -> float | None:
    """Total DPS with the socketed runes taken back out.

    Works on our own item and on a fetched listing alike: both carry the
    damage as tooltip ranges and the runes as `runeMods`.
    """
    aps = rune_free_aps(item)
    if not aps:
        return None
    combined = 0.0
    for names, flat, percent in RUNE_DAMAGE_TYPES:
        shown = sum(_average_range(text)
                    for n in names for text in property_texts(item, n))
        if shown <= 0:
            continue
        free = _strip_runes(shown, *_own_and_rune_totals(item, flat, percent))
        # Quality raises physical damage and nothing else, and the dps the
        # filter compares against is filed at 20% of it. Measured on four
        # listed maces: a +17% mace showing 112-160 at 1.10 aps is filed at
        # 153.45 pdps, which is the average rebuilt at 20% quality — while
        # its 1-7 lightning is filed at 4.4, exactly as shown.
        if names == PHYSICAL_DAMAGE:
            free = filed_at_baseline_quality(free, item)
        combined += free
    if combined <= 0:
        return None
    return combined * aps


def damage_filters(item: dict) -> dict[str, dict]:
    """Total DPS, with the socketed runes taken back out.

    Runes come off here for the same reason they come off the defences: the
    buyer sockets their own, and the rune has its own price. Both sides are
    stripped — the floor is built rune-free, and `meets_without_runes` then
    recomputes each listing rune-free and discards the ones that only cleared
    it while wearing a rune.

    Stripping only ONE side is what breaks. A rune-free floor against
    rune-inclusive listings admits every weapon between our real DPS and our
    stripped one: on one mace that gap was 448 against 482 and the cheapest
    match fell from 1 divine to 29 exalted, a weaker weapon that qualified
    only because the floor had dropped. That is an argument for stripping the
    listings too, which is now done, not for leaving our own runes in.

    Total DPS only, not pdps and edps alongside it. Splitting it pins the
    SOURCE of the damage: a weapon reaching the same DPS through fire instead
    of cold is a comparable, and constraining each component excludes it.
    Measured live on one mace — 65 matches with all three filters, 995 with
    DPS alone.

    Attacks per Second and Critical Chance stay unfiltered. Both are traded
    off against damage rather than added to it — a slower, harder-hitting
    weapon is not a worse one — so a minimum on either excludes comparables
    rather than weak items.
    """
    dps = rune_free_dps(item)
    return {} if dps is None else {"dps": {"min": round(dps, 1)}}
