"""Mods the game prints over more than one line, put back together.

"112% increased Effect of Jewel Socket Passive Skills" and "containing
Corrupted Magic Jewels" are one mod of The Adorned. Apart, neither is in the
trade site's table, and the search asked for any copy of the jewel at all.
"""

from __future__ import annotations

from functools import lru_cache

from sox.itemtext import split_marker, strip_rolls
from sox.valuation.allowlists import load_split_mods
from sox.valuation.mods import normalize_mod, strip_annotation


@lru_cache(maxsize=1)
def _by_first_line() -> dict[str, list[tuple[str, ...]]]:
    """First line -> every mod that opens with it, the longest first."""
    found: dict[str, list[tuple[str, ...]]] = {}
    for lines in load_split_mods():
        mod = tuple(normalize_mod(line) for line in lines)
        found.setdefault(mod[0], []).append(mod)
    for mods in found.values():
        mods.sort(key=len, reverse=True)
    return found


def rejoin(section: list[str]) -> tuple[list[str], set[str]]:
    """The section with each such mod on one line, and which lines those are.

    The ranges stay in the text. A "(fractured)" or "(rune)" on any of its
    lines is the mod's, and goes to the end, where a mod of one line has it.
    """
    plain = [strip_rolls(strip_annotation(split_marker(line)[0])) for line in section]
    shapes = [normalize_mod(text) for text in plain]
    out, joined, at = [], set(), 0
    while at < len(section):
        size = next((len(mod) for mod in _by_first_line().get(shapes[at], ())
                     if tuple(shapes[at:at + len(mod)]) == mod), 1)
        line = section[at]
        if size > 1:
            parts = [split_marker(part) for part in section[at:at + size]]
            line = " ".join(strip_annotation(text) for text, _ in parts)
            marker = next((marker for _, marker in parts if marker), None)
            line += f" ({marker})" if marker else ""
            joined.add(line)
        out.append(line)
        at += size
    return out, joined
