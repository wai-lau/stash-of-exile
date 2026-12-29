"""What a tablet is searched on: its base, the uses left, and its mods.

Measured live 2026-12-28, the ten cheapest of each. The base is most of the
price: of rares with every use left, Irradiated asks 17 to 34 ex, Ritual 85 to
153 and Abyss 170 to 255. A magic one that has been used asks a third to a half
of a full one: Irradiated 17 against 50 ex, Ritual 34 to 51 against 100.

The mods speak of the map and not of the player, so no build says which of them
a buyer wants. What each moved the ask by is measured per base instead
(scripts/fit_tablet_mods.py), and a search gives up the least of them first.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache

from sox.valuation.allowlists import DATA
from sox.valuation.categories import base_type, category_for
from sox.valuation.classify import Rarity, rarity_of
from sox.valuation.mods import normalize_mod
from sox.valuation.rolls import parse_values

USES_ID = "pseudo.pseudo_number_of_uses_remaining"
LESS = re.compile(r"% (reduced|slower|less) ", re.I)
FULL = 10      # the uses a tablet drops with, uniques aside


def is_tablet(item: dict) -> bool:
    return category_for(item) == "map.tablet"


def uses_filter(item: dict) -> dict | None:
    """At least the uses ours has, and never a full one against a used one.

    Full tablets are so many that a search holding both stops at the site's cap,
    and the cheaper used ones are missing from the sample it sorts. A unique has
    its own number, one for a Mastered Domain, so it gets the floor alone.
    """
    uses = item.get("usesLeft")
    if not uses or not is_tablet(item):
        return None
    value = {"min": uses}
    if uses < FULL and rarity_of(item) is not Rarity.UNIQUE:
        value["max"] = FULL - 1
    elif uses == 1:
        return None             # a floor of one is every tablet there is
    return {"id": USES_ID, "value": value}


def uses_text(item: dict) -> list[str]:
    wanted = uses_filter(item)
    if wanted is None:
        return []
    low, high = wanted["value"]["min"], wanted["value"].get("max")
    if high is None:
        return [f"uses left ≥ {low}"]
    return [f"uses left {low}" if low == high else f"uses left {low} to {high}"]


@lru_cache(maxsize=1)
def load_tablet_mods() -> dict:
    return json.loads((DATA / "tablet_mods.json").read_text())


def roll(text: str) -> float:
    """The number a mod rolled; "up to 100%" behind it is part of the wording."""
    values = parse_values(text)
    return values[0] if values else 1.0


def moves(text: str, base: str) -> float:
    """What the mod, at its roll, does to the log of the ask on this base."""
    table = load_tablet_mods()
    stat = table["stats"].get(normalize_mod(text)) or {}
    known = (table["bases"].get(base) or {}).get("mods", {}).get(stat.get("mod"))
    if known is None:
        return -math.inf        # too rare to have been measured: given up first
    have, per_roll, typical = known
    return have + per_roll * roll(text) / typical


def mod_rows(item: dict) -> list[tuple[dict, list[str]]]:
    """Each mod as a stat filter with its wording, the one that moves most first."""
    base, stats, rows = base_type(item) or "", load_tablet_mods()["stats"], []
    texts = [text for source in ("explicitMods", "fracturedMods", "desecratedMods")
             for text in item.get(source) or []]
    for text in sorted(texts, key=lambda text: -moves(text, base)):
        stat = stats.get(normalize_mod(text))
        if stat is None:
            continue
        value = _wanted(text) if "#" in stat["text"] else {}
        filters = [{"id": stat_id, "value": value} for stat_id in stat["ids"]]
        rows.append((filters[0] if len(filters) == 1 else {
            "type": "count", "value": {"min": 1}, "filters": filters}, [stat["text"]]))
    return rows


def _wanted(text: str) -> dict:
    """At least the roll in hand, not the floor of its range as on gear.

    A tablet's mod comes in one tier, so that floor is any roll of the mod: a
    Breach with 46% more Hiveblood (30-60) was held against 227 others from 19
    ex, where 15 at its own rolls ask about 170. The site files "20% reduced"
    as -20.
    """
    return {"max": -roll(text)} if LESS.search(text) else {"min": roll(text)}
