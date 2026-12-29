"""Fit src/sox/data/tablet_mods.json: what each tablet mod moves, base by base.

Input is one JSON object per line, a listed magic or rare tablet with every use
left, gathered evenly over price bands. Each mod comes with the stat id the
listing files it under, since the site's own table lacks half the wordings:
    {"base": "Abyss Tablet", "rarity": "rare", "ex": 120.0,
     "mods": [["12% increased Pack Size in Map", "explicit.stat_2017682521"]]}

    uv run --with numpy python scripts/fit_tablet_mods.py tablets.jsonl \
        --league "Conquerors of Wraeclast" --measured 2026-12-28

The figures only order a search: which mod is asked for longest while it is
widened. They are no price, since the sample is even over the bands and the
market is not.
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from fit_mod_worth import FOLDS, STRENGTHS, dump, matrix, ridge

from sox.valuation.mods import normalize_mod
from sox.valuation.tablets import roll

MIN_SEEN = 5
OUT = Path(__file__).resolve().parent.parent / "src/sox/data/tablet_mods.json"


def fit_base(rows, known):
    """({mod: [having it, per roll, typical roll]}, rank on held-out rows)."""
    items = [(row, {known[normalize_mod(text)][0]: roll(text) for text, _id in row["mods"]},
              {"rare": float(row["rarity"] == "rare"), "mods": float(len(row["mods"]))})
             for row in rows]
    seen = Counter(key for _row, mods, _rest in items for key in mods)
    keys = sorted(key for key, count in seen.items() if count >= MIN_SEEN)
    typical = {key: float(np.median([m[key] for _r, m, _x in items if key in m])) or 1.0
               for key in keys}
    X, y = matrix(items, keys, typical, ["mods", "rare"]), np.log([r["ex"] for r in rows])
    fold = np.random.default_rng(1).permutation(len(y)) % FOLDS
    held = {}
    for strength in STRENGTHS:
        held[strength] = guess = np.zeros(len(y))
        for f in range(FOLDS):
            coef, base = ridge(X[fold != f], y[fold != f], strength)
            guess[fold == f] = X[fold == f] @ coef + base
    best = min(STRENGTHS, key=lambda s: float(np.mean((held[s] - y) ** 2)))
    coef, _base = ridge(X, y, best)
    rank = np.corrcoef(held[best].argsort().argsort(), y.argsort().argsort())[0, 1]
    n = len(keys)
    return {key: [round(float(coef[i]), 3), round(float(coef[n + i]), 3), typical[key]]
            for i, key in enumerate(keys)}, float(rank)


def group_mods(rows):
    """{wording: (the mod it is, its text, every id of that mod)}.

    "An additional Strongbox" and "2 additional Strongboxes" are one mod at two
    rolls, and the first of them is filed under two ids.
    """
    texts, counts, by_id = {}, Counter(), defaultdict(set)
    for row in rows:
        for text, stat_id in row["mods"]:
            key = normalize_mod(text)
            counts[key] += 1
            texts.setdefault(key, re.sub(r"\d+(\.\d+)?", "#", text, count=1))
            by_id[stat_id].add(key)
    groups = []         # [wordings, ids], merged as long as two share a wording
    for stat_id, keys in sorted(by_id.items()):
        keys, ids = set(keys), {stat_id}
        for group in [g for g in groups if g[0] & keys]:
            groups.remove(group)
            keys, ids = keys | group[0], ids | group[1]
        groups.append((keys, ids))
    return {key: (max(sorted(keys), key=counts.get), texts[key], sorted(ids))
            for keys, ids in groups for key in keys}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("tablets", type=Path)
    parser.add_argument("--league", required=True)
    parser.add_argument("--measured", required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    bases = defaultdict(list)
    for line in args.tablets.open():
        row = json.loads(line)
        bases[row["base"]].append(row)
    known = group_mods([row for rows in bases.values() for row in rows])
    tables = {}
    for base, rows in sorted(bases.items()):
        mods, rank = fit_base(rows, known)
        tables[base] = {"items": len(rows), "mods": mods}
        print(f"{base:20} {len(rows):4} listings {len(mods):3} mods  rank {rank:.2f}")
    args.out.write_text(dump({
        "league": args.league, "measured": args.measured, "bases": tables,
        "stats": {key: {"mod": mod, "text": text, "ids": ids}
                  for key, (mod, text, ids) in sorted(known.items())}}))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
