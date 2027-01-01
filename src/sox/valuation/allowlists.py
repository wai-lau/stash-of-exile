"""Load the generated data files.

Produced by scripts/resolve_*.py against GGG's live tables. Do not hand-edit;
regenerate instead.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


@dataclass(frozen=True)
class ModEntry:
    ids: list[str]
    slug: str
    text: str
    weight: int
    category: str
    tags: tuple[str, ...] = ()
    local_ids: tuple[str, ...] = ()
    implicit_ids: tuple[str, ...] = ()
    relic_ids: tuple[str, ...] = ()
    subject: str = "self"
    minion_subtype: str | None = None
    ambiguous: bool = False
    less: bool = False      # reads "reduced", and is filed as minus an increase


@dataclass(frozen=True)
class BaseRules:
    ilvl_tiers: list[tuple[int, int]]
    slots: dict[str, int]
    named: dict[str, int]
    avoid: set[str] = field(default_factory=set)
    rune_prefixes: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class UniqueRules:
    thresholds: dict[str, float]
    entries: dict[str, int]


def _read(name: str) -> dict:
    with (DATA / name).open("rb") as fh:
        return tomllib.load(fh)


def load_mods() -> list[ModEntry]:
    raw = _read("mod_allowlist.toml")
    entries = []
    for category in raw.get("category", []):
        for mod in category.get("mod", []):
            entries.append(ModEntry(
                ids=list(mod["ids"]),
                slug=mod["slug"],
                text=mod["text"],
                weight=int(mod["weight"]),
                category=category["name"],
                tags=tuple(mod.get("tags", ())),
                local_ids=tuple(mod.get("local_ids", ())),
                implicit_ids=tuple(mod.get("implicit_ids", ())),
                subject=mod.get("subject", "self"),
                minion_subtype=mod.get("minion_subtype"),
                ambiguous=bool(mod.get("ambiguous", False)),
            ))
    return entries


def load_bases() -> BaseRules:
    raw = _read("base_allowlist.toml")
    tiers = sorted(
        ((int(t["min"]), int(t["weight"])) for t in raw.get("ilvl_tier", [])),
        key=lambda pair: -pair[0],
    )
    return BaseRules(
        ilvl_tiers=tiers,
        slots={s["category"]: int(s["weight"]) for s in raw.get("slot", [])},
        named={b["name"]: int(b["weight"]) for b in raw.get("named_base", [])},
        avoid={b["name"] for b in raw.get("avoid_base", [])},
        rune_prefixes={f["prefix"]: int(f["bonus_weight"]) for f in raw.get("rune_family", [])},
    )


def load_uniques() -> UniqueRules:
    raw = _read("unique_allowlist.toml")
    return UniqueRules(
        thresholds={k: float(v) for k, v in (raw.get("thresholds") or {}).items()},
        entries={u["name"]: int(u["weight"]) for u in raw.get("unique", [])},
    )


def _id_table(entries: dict[str, str | list[str]]) -> dict[str, tuple[str, ...]]:
    """Text -> every id filed under it. Two mods can share one wording."""
    return {text: (ids,) if isinstance(ids, str) else tuple(ids)
            for text, ids in entries.items()}


def load_notables() -> dict[str, tuple[str, ...]]:
    """Notable name -> trade2 stat ids. Prices Megalomaniac-class jewels.

    Two passives are called Devastation and two Strike True. The item says only
    the name, and both have listings, so both are searched.
    """
    return _id_table(_read("notables.toml").get("notable", {}))


def load_flags() -> dict[str, dict[str, tuple[str, ...]]]:
    """Group -> {value-less mod text: trade2 stat ids}.

    A mod carrying no number has no minimum to search at, so the query
    builder dropped it and the item went to market described only by its
    category. On a Mastered Domain tablet the biome IS the item — Forest 55
    ex against Desert 1 ex — and this is what lets it be searched.
    """
    return {group: _id_table(entries)
            for group, entries in _read("flag_mods.toml").items()}


def load_split_mods() -> list[list[str]]:
    """Every mod the game prints over more than one line, as its lines."""
    return _read("split_mods.toml").get("mods", [])


def load_base_types() -> list[str]:
    """Every item base name, longest first.

    A search that does not pin the base asks the market for a CATEGORY. An
    ilvl 81 Heavy Belt matched 5,595 belts whose cheapest were a Double Belt
    and a Mail Belt at 1 exalted; pinned, 4,896 Heavy Belts from 14.
    """
    return sorted(_read("item_bases.toml").get("types", []), key=len, reverse=True)


def load_skills() -> dict[str, list[str]]:
    """Granted skill name -> trade2 stat ids, for `Grants Skill: Level N X`.

    A list: three skill names carry two ids apiece — the plain skill and a
    triggered or reserved copy — and the item text names only the skill.
    """
    return {name: list(ids) for name, ids in _read("skills.toml").get("skill", {}).items()}
