"""What an item's mods add up to, priced one by one in its own slot.

The same mod is worth different things on different slots, so every slot has
its own table: what having the mod is worth, and how much of that rides on
the roll. The tables are fitted by scripts/fit_mod_worth.py on what listed
rares ask, and the estimate is their product, read off the item in hand with
no search at all.

It is an ASKING price, and a rough one: a typical item asks three to four
times more or less than its mods say. The median of a full search misses by
five. Among items on the same base at the same price, it picks the one that
leaves first two times in three.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache

from sox.valuation.allowlists import DATA
from sox.valuation.classify import Rarity, rarity_of
from sox.valuation.mods import normalize_mod
from sox.valuation.categories import category_for
from sox.valuation.damage import rune_free_dps
from sox.valuation.defences import DEFENCE_PROPERTIES, rune_free_defence
from sox.valuation.properties import any_quality, socket_count
from sox.valuation.rolls import parse_values

# A roll counts up to this many times the slot's typical one. Past it the fit
# has seen too few to say what the rest is worth.
ROLL_CAP = 3.0

# What the item is worth beyond its mods' own worth, each counted per mod.
EXTRAS = {"fractured": "a fractured mod", "desecrated": "a desecrated mod",
          "crafted": "a crafted mod", "tier 1": "tier 1 mods", "corrupted": "corrupted",
          "quality": "quality", "quality past 20": "quality",
          "1+ sockets": "rune sockets", "2+ sockets": "rune sockets",
          "3+ sockets": "rune sockets", "runes": "socketed runes"}


@dataclass(frozen=True)
class Worth:
    price_ex: float
    rows: tuple[tuple[str, float], ...]     # (mod or extra, times the price)
    unmeasured: tuple[str, ...]             # mods this slot has no figure for
    miss: float                             # typical miss, as a factor
    items: int                              # how many listings the slot rests on
    measured: str                           # when, YYYY-MM-DD


def mod_texts(item: dict) -> list[str]:
    return (list(item.get("explicitMods") or [])
            + list(item.get("fracturedMods") or [])
            + list(item.get("desecratedMods") or []))


def features(item: dict) -> tuple[dict[str, float], dict[str, float]]:
    """`(mods, rest)`: each mod's roll by its wording, then the base's own
    numbers and the extras. One reading for the fit and for the item in hand,
    or the two would drift apart."""
    mods: dict[str, float] = {}
    for text in mod_texts(item):
        values = parse_values(text)
        key = normalize_mod(text)
        mods[key] = mods.get(key, 0.0) + (sum(values) / len(values) if values else 1.0)
    quality, sockets = any_quality(item), socket_count(item)
    rest = {
        "fractured": float(len(item.get("fracturedMods") or [])),
        "desecrated": float(len(item.get("desecratedMods") or [])),
        "crafted": float(len(item.get("craftedMods") or [])),
        # A jewel's mods come in one tier, so there it would only count them.
        "tier 1": 0.0 if category_for(item) == "jewel" else float(
            sum(tier == 1 for tier in (item.get("modTiers") or {}).values())),
        "corrupted": float(bool(item.get("corrupted"))),
        "quality": min(quality, 20) / 20,
        "quality past 20": max(quality - 20, 0) / 10,
        # Each socket has a figure of its own: a third is worth far more than
        # a second, which most bases of two hands or a body armour can have.
        **{f"{n}+ sockets": float(sockets >= n) for n in (1, 2, 3)},
        "runes": float(bool(item.get("runeMods"))),
        "ilvl": float(item.get("ilvl") or 0),
        "dps": rune_free_dps(item) or 0.0,
    }
    for name, (code, flat, percent) in DEFENCE_PROPERTIES.items():
        if code in ("ar", "ev", "es"):
            total = rune_free_defence(item, name, flat, percent) or 0.0
            rest[code] = max(rest.get(code, 0.0), total)
    return mods, rest


@lru_cache(maxsize=1)
def load_worth() -> dict:
    path = DATA / "mod_worth.json"
    return json.loads(path.read_text()) if path.is_file() else {"slots": {}}


def estimate(item: dict, table: dict | None = None,
             divine_ex: float | None = None) -> Worth | None:
    """None when the slot was never measured, or the item is not a rare:
    a magic or normal item is priced as a base, not on its mods. None too for
    an unidentified rare, whose mods are there and not known."""
    if rarity_of(item) is not Rarity.RARE or not item.get("identified", True):
        return None
    table = table or load_worth()
    slot = table["slots"].get(category_for(item) or "")
    if slot is None:
        return None
    mods, rest = features(item)
    log_price = slot["base"]
    rows, unmeasured = [], []
    for text in dict.fromkeys(mod_texts(item)):
        key = normalize_mod(text)
        if key not in mods:
            continue
        roll = mods.pop(key)
        known = slot["mods"].get(key)
        if known is None:
            unmeasured.append(text)
            continue
        have, per_roll, typical = known
        part = have + per_roll * min(roll / typical, ROLL_CAP)
        log_price += part
        rows.append((text, math.exp(part)))
    extras: dict[str, float] = {}
    for name, value in rest.items():
        part = slot["rest"].get(name, 0.0) * value
        log_price += part
        if name in EXTRAS and value and name in slot["rest"]:
            extras[EXTRAS[name]] = extras.get(EXTRAS[name], 0.0) + part
    rows += [(label, math.exp(part)) for label, part in extras.items()]
    # A rare with nothing to it still asks something, so under the floor the
    # mods move the price by only a part of what they say.
    floor, part_below = table.get("floor") or (-math.inf, 1.0)
    if log_price < floor:
        log_price = floor + part_below * (log_price - floor)
    # Nothing was measured past the dearest asks of the slot.
    price = min(math.exp(log_price), slot.get("most", math.inf))
    # Fitted in exalted at one day's rate. Gear is quoted in divine, so the
    # figure follows the divine when that moves.
    if divine_ex and table.get("divine_ex"):
        price *= divine_ex / table["divine_ex"]
    rows.sort(key=lambda row: -row[1])
    return Worth(price, tuple(rows), tuple(unmeasured), slot["miss"], slot["items"],
                 table["measured"])


def ask_for(days: float, price_ex: float, source: str = "mods",
            table: dict | None = None) -> float | None:
    """What to ask for even odds that the listing is gone within `days`.

    `price_ex` is what the ask is measured against: the cheapest comparable a
    search found (`source` "low"), which predicts a sale far better, or the
    mods' worth ("mods") when no search found one.

    From listings looked at again and again: the rate at which they left, by
    what they asked against that price and by how long they had been up, since
    a listing slows down as it ages. A listing taken down looks the same as one
    sold, so the real odds are a little worse.
    """
    curve = _sale_curve(source, table)
    if curve is None or price_ex <= 0:
        return None
    base, per_doubling, per_age = curve["rate"]
    slope = 1.0 + per_age
    # The chance is 1 - exp(-rate * hours ** slope / slope); solved for the rate.
    needed = math.log(math.log(2.0) * slope / (days * 24.0) ** slope)
    doublings = (needed - base + per_age * math.log(24.0)) / per_doubling
    # The tracked listings reach no further than this many times the price.
    most = curve["most"]
    return price_ex * min(max(2.0 ** doublings, 1 / most), most)


def week_range(price_ex: float, source: str = "mods",
               table: dict | None = None) -> tuple[float, float] | None:
    """How far off the week's ask may be: nine refits in ten land in here."""
    curve = _sale_curve(source, table)
    if curve is None or price_ex <= 0:
        return None
    low, high = curve["week"]
    return price_ex * low, price_ex * high


def _sale_curve(source: str, table: dict | None) -> dict | None:
    return ((table or load_worth()).get("sale") or {}).get(source)
