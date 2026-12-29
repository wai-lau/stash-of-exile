"""What the trade site files an item under, and the base it is bought as.
"""

from __future__ import annotations

from functools import lru_cache

from sox.valuation.allowlists import load_base_types

# Item Class -> trade category. Item Class comes straight from the clipboard.
ITEM_CLASS_CATEGORIES = {
    "body armours": "armour.chest", "helmets": "armour.helmet",
    "gloves": "armour.gloves", "boots": "armour.boots",
    # 1.0 split shields three ways in the filters and kept `armour.shield`
    # as "Any Shield". Listings name the narrow type, so both are read; the
    # clipboard says "Shields" for all three, so see SHIELD_TYPES.
    "shields": "armour.shield", "foci": "armour.focus",
    "tower shields": "armour.towershield", "targes": "armour.targe",
    "crest shields": "armour.crestshield",
    "quivers": "armour.quiver", "bucklers": "armour.buckler",
    "amulets": "accessory.amulet", "rings": "accessory.ring",
    "belts": "accessory.belt",
    "bows": "weapon.bow", "crossbows": "weapon.crossbow",
    "wands": "weapon.wand", "sceptres": "weapon.sceptre",
    "staves": "weapon.staff", "quarterstaves": "weapon.warstaff",
    "spears": "weapon.spear", "one hand maces": "weapon.onemace",
    "two hand maces": "weapon.twomace", "flails": "weapon.flail",
    "daggers": "weapon.dagger", "claws": "weapon.claw",
    # A talisman is filed under WEAPONS, not accessories. An unmapped class
    # cannot be searched at all: a rare Alpha Talisman scoring 10 came back
    # unpriced, and the row above it said only "Talismans" with no category
    # after it, which is the whole tell.
    "talismans": "weapon.talisman",
    # The rest of the melee families the trade filters carry. Named from the
    # convention the maces above already set: no PoE2 sword or axe has been
    # seen on the clipboard here, and a key that never matches costs nothing,
    # while a missing one costs the whole price.
    "one hand swords": "weapon.onesword", "two hand swords": "weapon.twosword",
    "one hand axes": "weapon.oneaxe", "two hand axes": "weapon.twoaxe",
    "traps": "weapon.trap",
    "jewels": "jewel",
    # A cut gem. The exchange and the index price the UNCUT ones by level
    # and had never seen a Lineage support: Styrn's Ferocity, an endgame-only
    # drop, came back "no-category" while the trade filters carry a category
    # per gem class. Verified against /api/trade2/data/filters.
    "skill gems": "gem.activegem", "support gems": "gem.supportgem",
    "meta gems": "gem.metagem",
    "waystones": "map.waystone", "tablet": "map.tablet",
    "relics": "sanctum.relic", "charms": "flask.charm",
    "life flasks": "flask.life", "mana flasks": "flask.mana",
}

# The base name says which of the three a "Shields" item is. "Any Shield" is
# no fallback to be happy with: it answers with foci and bucklers too, and of
# 350 rares taken from it on 2026-12-25, 201 were one of those.
SHIELD_TYPES = (
    ("tower shield", "armour.towershield"),
    ("crest shield", "armour.crestshield"),
    ("targe", "armour.targe"),
)

# Fallback when the Item Class is unrecognised. The endgame item classes are
# many and irregular — "Inscribed Ultimatum" is its own Item Class — but the
# base name carries the family reliably.
BASE_NAME_CATEGORIES = (
    ("waystone", "map.waystone"),
    ("tablet", "map.tablet"),
    ("barya", "map.barya"),
    ("ultimatum", "map.ultimatum"),
    ("breachstone", "map.breachstone"),
    ("logbook", "map.logbook"),
    ("fragment", "map.fragment"),
    ("simulacrum", "map.fragment"),
    ("relic", "sanctum.relic"),
    ("charm", "flask.charm"),
    ("jewel", "jewel"),
    # The site has no narrower category for a coin, and its base is asked for.
    ("prospero's coin", "accessory"),
)


def category_for(item: dict) -> str | None:
    by_class = ITEM_CLASS_CATEGORIES.get((item.get("itemClass") or "").casefold())
    if by_class == "armour.shield":
        base = (item.get("baseType") or "").casefold()
        return next((c for name, c in SHIELD_TYPES if name in base), by_class)
    if by_class:
        return by_class
    haystack = f"{item.get('itemClass') or ''} {item.get('baseType') or ''}".casefold()
    for needle, category in BASE_NAME_CATEGORIES:
        if needle in haystack:
            return category
    return None


@lru_cache(maxsize=1)
def _base_types() -> tuple[str, ...]:
    return tuple(load_base_types())


def base_type(item: dict) -> str | None:
    """The base a normal, magic or unique item is bought as.

    The clipboard does not always give it cleanly. A magic item wraps its
    base in affixes and a normal one with quality prefixes "Superior", so the
    longest known base the line contains is the base:

        Crackling Temple Maul of the Brute   ->  Temple Maul
        Superior Divine Crown                ->  Divine Crown

    None when nothing matches, and then the search stays on its category
    rather than pinning a base that was guessed at.
    """
    line = " ".join((item.get("baseType") or item.get("typeLine") or "").split())
    if not line:
        return None
    padded = f" {line} "
    for base in _base_types():
        if f" {base} " in padded:
            return base
    return None
