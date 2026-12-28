"""What a tablet is searched on besides its mods: its base and the uses left.

Measured live 2026-12-28, the ten cheapest of each. The base is most of the
price: of rares with every use left, Irradiated asks 17 to 34 ex, Ritual 85 to
153 and Abyss 170 to 255. A magic one that has been used asks a third to a half
of a full one: Irradiated 17 against 50 ex, Ritual 34 to 51 against 100.
"""

from __future__ import annotations

from sox.valuation.categories import category_for
from sox.valuation.classify import Rarity, rarity_of

USES_ID = "pseudo.pseudo_number_of_uses_remaining"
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
