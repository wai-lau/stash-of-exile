"""The item's own totals as trade floors: damage, defences and sockets."""

from __future__ import annotations

from sox.valuation.damage import LOCAL_DAMAGE_MODS, damage_filters
from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum
from sox.valuation.properties import property_number, socket_count
from sox.valuation.stat_filters import searchable_mods


def equipment_floors(item: dict) -> tuple[dict, list[str]]:
    """The equipment filters, and each one as a line of the report."""
    all_mods = searchable_mods(item)
    equipment: dict = dict(damage_filters(item))
    # Each defence filter is a line of the query too. The mods feeding it
    # are searched through the displayed total, so they appear in neither
    # list — and boots searched "as es" showed nothing that said why.
    lines: list[str] = []
    # The DPS floor is the whole of a weapon's damage in one filter, and
    # this is the only line the report has for it: "was the dps searched?"
    # was asked of a spear whose searched list showed the socket and
    # quality floors and stopped.
    if "dps" in equipment:
        feeders = [t for t in all_mods if any(p.search(t) for p in LOCAL_DAMAGE_MODS)]
        lines.append(f"dps ≥ {equipment['dps']['min']}"
                     + (f" from {', '.join(feeders)}" if feeders else ""))
    for prop_name, (filter_id, flat, percent) in DEFENCE_PROPERTIES.items():
        value = equipment_minimum(item, prop_name, flat, percent)
        if value:
            equipment[filter_id] = {"min": value}
            feeders = [t for t in all_mods if flat.search(t) or percent.search(t)]
            lines.append(f"{prop_name.lower()} ≥ {value}"
                         + (f" from {', '.join(feeders)}" if feeders else ""))

    # The socket count is a floor like the defences: a listing with fewer
    # sockets is a worse item wearing our numbers, whatever else it shows.
    sockets = socket_count(item)
    if sockets:
        equipment["rune_sockets"] = {"min": sockets}
        lines.append(f"rune sockets ≥ {sockets}")
    return equipment, lines


def defence_mod_texts(item: dict) -> list[str]:
    """Item mods that feed an equipment filter rather than a stat filter.

    They are not in the allowlist and score nothing, but they ARE part of the
    search — through the item's displayed total — so the breakdown must not
    show them as ignored.
    """
    out = []
    for prop_name, (_id, flat, percent) in DEFENCE_PROPERTIES.items():
        if property_number(item, prop_name) is None:
            continue
        for text in searchable_mods(item):
            if (flat.search(text) or percent.search(text)) and text not in out:
                out.append(text)

    # A weapon's damage mods are covered by dps/pdps/edps the same way. Left
    # as stat filters too they would be asked for twice — and worse, they pin
    # the SOURCE: a weapon with the same elemental DPS rolled as fire instead
    # of cold is a comparable, and searching "Adds # to # Cold Damage"
    # excludes it.
    if damage_filters(item):
        for text in searchable_mods(item):
            if any(p.search(text) for p in LOCAL_DAMAGE_MODS) and text not in out:
                out.append(text)
    return out
