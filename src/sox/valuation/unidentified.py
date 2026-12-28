"""What to ask the market about an item nobody has identified.

Its mods are unknown, so there is nothing to compare but what the tooltip
shows: the rarity, the base, the tier printed behind the word ("Unidentified
(Tier 4)") and the item level. It is searched against other unidentified
copies only, because an identified one is priced on mods this one may not have.

The tier is most of the price. Live on 2026-12-28, the ten cheapest
unidentified rare rings asked 1 augmentation each at any tier, up to 13 exalted
at tier 4 and up, and 1 to 5 chaos at tier 5. The item level is worth less, so it
is the first thing given up when nothing is listed.
"""

from __future__ import annotations

from sox.valuation.classify import Rarity, rarity_of

# What each rung still asks for besides the rarity and the base.
RUNGS = (("tier", "ilvl"), ("tier",), ())
RUNG_NAMES = ("same item level", "any item level", "any tier")


def is_unidentified(item: dict) -> bool:
    return not item.get("identified", True)


def describe(item: dict) -> str:
    """"unidentified (tier 4)", as the tooltip words it."""
    tier = item.get("unidentifiedTier")
    return f"unidentified (tier {tier})" if tier else "unidentified"


def build(item: dict, category: str, status: str, relax: int) -> tuple[dict, list[str]]:
    """The query for one rung, and its lines for the report."""
    from sox.valuation.categories import base_type
    from sox.valuation.waystones import waystone_tier

    asked = RUNGS[min(relax, len(RUNGS) - 1)]
    rarity = rarity_of(item) or Rarity.RARE
    types: dict = {"category": {"option": category}, "rarity": {"option": rarity.value}}
    misc: dict = {"identified": {"option": "false"}}
    filters: dict = {"type_filters": {"filters": types}, "misc_filters": {"filters": misc}}
    query: dict = {
        "query": {"status": {"option": status}, "filters": filters,
                  "stats": [{"type": "and", "filters": []}]},
        "sort": {"price": "asc"},
    }
    shown = ["unidentified"]

    waystone = waystone_tier(item)
    if waystone:
        # The tier is in the name, and a higher one is at least as good.
        filters["map_filters"] = {"filters": {"map_tier": {"min": waystone}}}
        head = f"{rarity.value} · waystone tier ≥ {waystone}"
    else:
        base = base_type(item) or item.get("baseType")
        if base:
            query["query"]["type"] = base
        head = " · ".join(filter(None, (rarity.value, base)))
        tier, ilvl = item.get("unidentifiedTier"), item.get("ilvl")
        if tier and "tier" in asked:
            misc["unidentified_tier"] = {"min": tier}
            shown[0] += f", tier ≥ {tier}"
        if ilvl and "ilvl" in asked:
            types["ilvl"] = {"min": int(ilvl)}
            shown.append(f"item level ≥ {ilvl}")
    # As for any other item: a corrupted copy is not as good as an untouched one.
    if not item.get("corrupted") and not item.get("sanctified"):
        misc["corrupted"] = misc["sanctified"] = {"option": "false"}
    return query, [head, *shown]
