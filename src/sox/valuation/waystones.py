"""What a waystone is worth running for, and what its sale is searched on.

A waystone is bought on the totals at the top of its tooltip. They are summed
here into a loot score, held against what each total sells for alone, and
turned into the endgame filters of the search.
"""

from __future__ import annotations

import re

from sox.valuation.properties import property_number

# Clipboard property name -> map_filters id. Verified against
# /api/trade2/data/filters -> map_filters ("Endgame Filters"): the API
# labels map_rare_monsters "Monster Rarity" and map_magic_monsters "Monster
# Effectiveness", the tooltip's own words.
#
# A waystone is bought on the totals at the top of the item, not on the mods
# that produced them. Since 0.5 every waystone mod carries a fixed loot line
# and the tooltip sums them into these five; a buyer reads the five and
# nothing else, so the comparable is a stone at least as good on all of them.
# (Before 0.5, measured live on securable T16s one stat at a time, only item
# rarity moved the price — 57+ took the floor from 95 ex to 280 while drop
# chance and monster rarity left it standing. Monster rarity is now the loot
# stat and that measurement is void.) Revives, gold and experience are not
# loot and are not sent.
WAYSTONE_PROPERTIES = {
    "Item Rarity": "map_iir",
    "Pack Size": "map_packsize",
    "Monster Rarity": "map_rare_monsters",
    "Monster Effectiveness": "map_magic_monsters",
    "Waystone Drop Chance": "map_bonus",
}

# What a waystone's totals are worth as loot: the expected loot of a stone, as a
# sum of its totals. Worked out 2026-12-26 from the 1.0 game data (what each
# total does to packs, rares and drops), with what it does not say, such as how
# many monsters a map holds, drawn over wide ranges (docs/waystones.md). The sum
# puts random fifteens in the order of their expected loot at 0.96 out of 1. The
# weights before it, 1 / 1 / 0.5 / 0.5, managed 0.90. Drop chance only drops
# more waystones.
LOOT_WEIGHTS = {
    "Monster Rarity": 0.9,
    "Pack Size": 0.9,
    "Monster Effectiveness": 0.6,
    "Item Rarity": 0.7,
}
LOOT_BANDS = ((90, "chase"), (70, "juice it"), (50, "run it"), (0, "reroll"))

# From here a stone is worth running, and its sale price is searched too
# (owner rule, 2026-12-26). The juice-it band, about one random fifteen in six.
RUN_LOOT = 70

# Up to this many divines a stone worth running is run; above it, it is sold.
# Loot half again a plain stone's costs 1 ex, and the best stone there is, at
# ten divines, gives about a twentieth of a plain map more than one for a chaos
# orb. Published 1.0 farms earn 2 to 4.5 divines a map, so that is worth about
# this much.
RUN_UNDER_DIV = 0.25

# Where each total alone starts to sell. Measured 2026-12-26
# (docs/waystones.md): under these a fifteen is the tier's 1 to 5 ex, at them it
# asks a chaos orb or more, whatever the total does for loot. One league's
# numbers; re-measure them.
SALE_CLIFFS = {
    "Monster Rarity": 60,
    "Pack Size": 35,
    "Item Rarity": 60,
    "Monster Effectiveness": 45,
    "Waystone Drop Chance": 120,
}


def loot_score(item: dict) -> tuple[int, str] | None:
    """The tooltip's totals as one number, and what to do with the stone.

    None when the item carries none of the totals — it is not a waystone.
    An integer, and the band is the integer's: a 64.6 printed as 65 and
    banded as "run it" read as a contradiction.
    """
    totals = {name: property_number(item, name) for name in LOOT_WEIGHTS}
    if all(value is None for value in totals.values()):
        return None
    exact = sum((totals[name] or 0) * weight for name, weight in LOOT_WEIGHTS.items())
    # Half up, as a reader rounds. round() is banker's: 42.5 printed 42.
    score = int(exact + 0.5)
    return score, loot_verdict(score)


def loot_verdict(score: int) -> str:
    return next(label for floor, label in LOOT_BANDS if score >= floor)


# The tier lives in the base name — "Waystone (Tier 14)" — not in the
# property block.
_WAYSTONE_TIER = re.compile(r"\(Tier (\d+)\)")


def waystone_tier(item: dict) -> int | None:
    tier = _WAYSTONE_TIER.search(item.get("baseType") or "")
    return int(tier.group(1)) if tier else None


def for_sale(item: dict) -> tuple[str, ...]:
    """The totals at their market cliffs on a stone not worth running.

    Such a stone looks good and is not: sell it. Empty for a stone worth
    running, whose price decides (`run_or_sell`), and for one under every
    cliff, which the tier's book prices.
    """
    loot = loot_score(item)
    if loot is None or loot[0] >= RUN_LOOT:
        return ()
    return _at_cliff(item)


def _at_cliff(item: dict) -> tuple[str, ...]:
    return tuple(name for name, cliff in SALE_CLIFFS.items()
                 if (property_number(item, name) or 0) >= cliff)


def sale_searches(item: dict) -> tuple[tuple[str, ...], ...]:
    """The totals to search a stone's sale price on, best question first.

    Empty when the tier's book prices it. A stone worth running, or one with a
    total at its cliff, is asked for on every loot total it has: over 20 listed
    stones that landed on their own ask, typically within 1.1 times, where the
    totals at their cliff alone were 15 times under it, because two middling
    totals together sell too (monster rarity 43 with effectiveness 31 asks 146
    ex, and either alone 1). When nothing as good is listed, the fewer totals
    that carry the price are asked for instead, and the answer is a floor.
    """
    loot = loot_score(item)
    cliff = _at_cliff(item)
    if loot is None or not (loot[0] >= RUN_LOOT or cliff):
        return ()
    worth = {name: (property_number(item, name) or 0) * weight
             for name, weight in LOOT_WEIGHTS.items()}
    every = tuple(name for name in WAYSTONE_PROPERTIES
                  if worth.get(name) or name in cliff)
    fewer = cliff or tuple(sorted(worth, key=worth.get, reverse=True)[:2])
    return (every,) if set(fewer) == set(every) else (every, fewer)


def run_or_sell(item: dict, price_ex: float | None, divine_ex: float | None) -> str:
    """"run it" or "sell it" for a stone worth running, once it has a price."""
    loot = loot_score(item)
    if loot is None or loot[0] < RUN_LOOT or not price_ex or not divine_ex:
        return ""
    return "sell it" if price_ex > RUN_UNDER_DIV * divine_ex else "run it"


def sale_texts(item: dict) -> tuple[str, ...]:
    """`for_sale`, worded for the report: "item rarity 84% clears 80"."""
    return tuple(
        f"{_MAP_FILTER_TEXT[WAYSTONE_PROPERTIES[name]][0]} {property_number(item, name)}% "
        f"clears {SALE_CLIFFS[name]}"
        for name in for_sale(item)
    )


def waystone_filters(item: dict, category: str,
                     only: tuple[str, ...] | None = None) -> dict:
    """The endgame totals the item is bought on, as trade minimums.

    Like a defence total, these are the honest measure of the item — the
    displayed number already includes every mod that feeds it — so they sit
    beside the stat ladder rather than in it and survive every rung. The tier
    is a floor like everything else: a higher tier is at least as good, and
    the search has no maximums. Zero constrains nothing and is not sent.

    `only` names the totals to send (`sale_searches`), and `()` sends the
    tier alone: the floor for a sixteen nothing as good is listed against,
    whose bulk book is bait.
    """
    if not category.startswith("map."):
        return {}
    out: dict = {}
    tier = waystone_tier(item)
    if tier:
        out["map_tier"] = {"min": tier}
    for prop_name, filter_id in WAYSTONE_PROPERTIES.items():
        if only is not None and prop_name not in only:
            continue
        value = property_number(item, prop_name)
        if value is not None and value > 0:
            out[filter_id] = {"min": value}
    return out


# How the report words each filter. The tier is a count and carries no unit.
_MAP_FILTER_TEXT = {
    "map_tier": ("tier", ""),
    "map_iir": ("item rarity", "%"),
    "map_packsize": ("pack size", "%"),
    "map_rare_monsters": ("monster rarity", "%"),
    "map_magic_monsters": ("effectiveness", "%"),
    "map_bonus": ("drop chance", "%"),
}


def waystone_stat_texts(item: dict, category: str,
                        only: tuple[str, ...] | None = None) -> list[str]:
    """The endgame minimums as the report words them.

    Read off the same filters the query sends, so the two cannot drift —
    every mod on a waystone scores +0, and without this the market row reads
    as resting on nothing at all.
    """
    return [
        f"{_MAP_FILTER_TEXT[fid][0]} {value['min']}{_MAP_FILTER_TEXT[fid][1]}+"
        for fid, value in waystone_filters(item, category, only).items()
    ]
