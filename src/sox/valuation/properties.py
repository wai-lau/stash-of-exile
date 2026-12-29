"""The numbers and lines an item's own text shows.

Read the same way off the clipboard and off a listing, whose text wraps every
game term in markup. The quality rule lives here too: the trade filters file
every defence and physical damage as if the item had 20% quality.
"""

from __future__ import annotations

import re
from collections.abc import Callable

# The trade filters do not compare the number an item shows. Every defence in
# a listing's `extended` block — the field ar/es/ev actually read — is
# normalised to 20% quality: a 0-quality boot showing 78 Armour is filed at
# 94, and one at 15% quality showing 95 is filed at 99.
#
#     filed = shown * 1.2 / (1 + quality/100)
#
# Our floor came off the clipboard un-normalised. A search for "at least my 94
# Armour" therefore asked for items FILED at 94 — a fifth weaker than ours —
# and the rune check then threw every one of them out for a reason that had
# nothing to do with runes: of 30 listings dropped as rune-inflated on one
# pair of boots, 29 carried no rune at all.
QUALITY_BASELINE = 20


def quality_percent(item: dict) -> int:
    """The item's quality, from the clipboard or from a listing payload.

    Not a ring's "Quality (Mana Modifiers)", which raises none of its totals.
    """
    return _quality(item, lambda name: name == "Quality")


def any_quality(item: dict) -> int:
    """The same with a ring's or an amulet's quality counted too."""
    return _quality(item, lambda name: name.startswith("Quality"))


def _quality(item: dict, wanted: Callable[[str], bool]) -> int:
    for prop in item.get("properties") or []:
        if not wanted(clean_markup(prop.get("name", ""))):
            continue
        values = prop.get("values") or []
        if values and values[0]:
            try:
                return int(str(values[0][0]).split()[0].strip("+").rstrip("%"))
            except (ValueError, IndexError):
                return 0
    return 0


def socket_count(item: dict) -> int:
    """How many rune sockets the item carries, from its "Sockets: S S" line.

    Only the S sockets: a meta gem's "Sockets: G G G G" holds skill gems,
    which the rune_sockets filter does not count.
    """
    for prop in item.get("properties") or []:
        if clean_markup(prop.get("name", "")) != "Sockets":
            continue
        values = prop.get("values") or []
        if values and values[0]:
            return str(values[0][0]).split().count("S")
    return 0


def filed_at_baseline_quality(value: float, item: dict) -> float:
    """A total as the trade filters file it: normalised to 20% quality."""
    return value * (1 + QUALITY_BASELINE / 100) / (1 + quality_percent(item) / 100)


# Listing payloads wrap every game term in markup: "[Evasion|Evasion Rating]"
# renders as "Evasion Rating", "[Quality]" as "Quality".
_MARKUP_ALIAS = re.compile(r"\[[^\]|]*\|([^\]]*)\]")
_MARKUP_PLAIN = re.compile(r"\[([^\]]*)\]")


def clean_markup(text: str) -> str:
    return _MARKUP_PLAIN.sub(r"\1", _MARKUP_ALIAS.sub(r"\1", text or ""))


def listing_texts(item: dict, key: str) -> list[str]:
    """Mod descriptions under `key`, with their markup stripped.

    Each carries its ACTUAL roll inline — "292% increased Evasion and Energy
    Shield" — which is what a defence total has to be unwound with.
    """
    out = []
    for mod in item.get(key) or []:
        text = mod.get("description") if isinstance(mod, dict) else mod
        if text:
            out.append(clean_markup(text))
    return out


def property_texts(item: dict, name: str) -> list[str]:
    """Every value under a property, matched through its markup.

    Both halves cost real damage. A listing names the line
    "[Physical] Damage", so an exact-name lookup found no physical damage on
    ANY listing and computed a mace's dps from its elemental alone — 124.7
    against the 216.78 the API had already worked out.

    And a weapon carrying two elemental types stops printing them by name:
    both collapse into one "Elemental Damage" line holding a range apiece,
    "9-13, 6-86", which read at its first value alone loses the rest. The two
    of them are 88.35 edps, and the first is 17.
    """
    for prop in item.get("properties") or []:
        if clean_markup(prop.get("name", "")) == name:
            return [str(value[0]) for value in (prop.get("values") or []) if value]
    return []


def property_text(item: dict, name: str) -> str | None:
    values = property_texts(item, name)
    return values[0] if values else None


def property_number(item: dict, name: str) -> int | None:
    for prop in item.get("properties") or []:
        if prop.get("name") == name:
            values = prop.get("values") or []
            if values and values[0]:
                try:
                    return int(str(values[0][0]).split()[0].rstrip("%"))
                except (ValueError, IndexError):
                    return None
    return None
