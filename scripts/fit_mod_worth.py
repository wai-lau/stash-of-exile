"""Fit src/sox/data/mod_worth.json: what each mod is worth on each slot.

Input is one JSON object per line, a listed rare each:
    {"slot": "armour.boots", "text": <Ctrl+C text>, "ex": 120.0, "seller": 17,
     "weight": 0.8}
`seller` only has to tell sellers apart; nothing of it reaches the output.
`weight` is how many real listings the line stands for, for listings gathered
by price band. The mods are fitted unweighted, which ranks items best, and the
price level is then set on the weighted ones: without that step a sample three
quarters of which asked a divine or more priced everything too high.

    uv run --with numpy python scripts/fit_mod_worth.py listings.jsonl \
        --league "Conquerors of Wraeclast" --divine 325.7 --measured 2026-12-25

Every slot is fitted alone, on all its mods at once, so a mod is not paid for
the company it keeps. A seller's items never sit on both sides of a check:
one seller's twenty copies would vouch for each other. The miss written per
slot is that check's, not the fit's own.
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from sox import itemtext
from sox.valuation.worth import ROLL_CAP, features

# Five is enough because the fit shrinks what few listings show. At 20 the
# check was no better on average, and jewels had figures for 18 of their
# mods instead of 139, with a typical miss of 4.8x instead of 4.4x.
MIN_SEEN = 5           # listings a mod needs on a slot before it gets a figure
MIN_ITEMS = 150        # listings a slot needs before it gets a table
STRENGTHS = (10.0, 30.0, 100.0, 300.0, 1000.0)
FOLDS = 5
OUT = Path(__file__).resolve().parent.parent / "src/sox/data/mod_worth.json"


def read(line: str):
    row = json.loads(line)
    mods, rest = features(itemtext.parse(row["text"]))
    return row, mods, rest


def matrix(items, keys, typical, names):
    X = np.zeros((len(items), 2 * len(keys) + len(names)))
    at = {key: i for i, key in enumerate(keys)}
    for n, (_row, mods, rest) in enumerate(items):
        for key, roll in mods.items():
            if key in at:
                X[n, at[key]] = 1.0
                X[n, len(keys) + at[key]] = min(roll / typical[key], ROLL_CAP)
        X[n, 2 * len(keys):] = [rest.get(name, 0.0) for name in names]
    return X


def ridge(X, y, strength):
    mean, spread = X.mean(0), X.std(0)
    spread[spread < 1e-9] = np.inf          # a column that never moves says nothing
    Z = (X - mean) / spread
    coef = np.linalg.solve(Z.T @ Z + strength * np.eye(Z.shape[1]),
                           Z.T @ (y - y.mean())) / spread
    return coef, y.mean() - mean @ coef


def level(estimate, y, w):
    """(shift, scale) that sets the estimates on the real spread of asks."""
    X = np.column_stack([np.ones(len(y)), estimate]) * np.sqrt(w)[:, None]
    return np.linalg.lstsq(X, y * np.sqrt(w), rcond=None)[0]


def weighted_median(values, w):
    order = np.argsort(values)
    return float(values[order][np.searchsorted(np.cumsum(w[order]), w.sum() / 2)])


def fit_slot(job):
    slot, items = job
    seen = Counter(key for _row, mods, _rest in items for key in mods)
    keys = sorted(key for key, count in seen.items() if count >= MIN_SEEN)
    typical = {key: float(np.median([m[key] for _r, m, _x in items if key in m])) or 1.0
               for key in keys}
    names = sorted({name for _r, _m, rest in items for name in rest})
    X = matrix(items, keys, typical, names)
    y = np.log([row["ex"] for row, _m, _x in items])
    sellers = np.unique([row["seller"] for row, _m, _x in items], return_inverse=True)[1]
    w = np.array([row.get("weight", 1.0) for row, _m, _x in items])
    fold = sellers % FOLDS
    held = {s: np.zeros(len(y)) for s in STRENGTHS}
    for f in range(FOLDS):
        train, test = fold != f, fold == f
        for s in STRENGTHS:
            coef, base = ridge(X[train], y[train], s)
            held[s][test] = X[test] @ coef + base
    best = min(STRENGTHS, key=lambda s: float(np.mean((held[s] - y) ** 2)))
    coef, base = ridge(X, y, best)
    shift, scale = level(held[best], y, w)
    coef, base, checked = coef * scale, shift + base * scale, shift + held[best] * scale
    n = len(keys)
    miss = float(np.exp(weighted_median(np.abs(checked - y), w)))
    table = {
        "items": len(items), "miss": round(miss, 2), "base": round(float(base), 4),
        "mods": {key: [round(float(coef[i]), 4), round(float(coef[n + i]), 4),
                       round(typical[key], 3)] for i, key in enumerate(keys)},
        "rest": {name: round(float(coef[2 * n + i]), 6) for i, name in enumerate(names)},
    }
    ids = [row.get("id") for row, _m, _x in items]
    return slot, table, best, ids, checked, y


def dump(table):
    """JSON with one mod per line, so a refit reads as a diff."""
    text = json.dumps(table, indent=1, ensure_ascii=False)
    return re.sub(r"\[\s+([-\d.,\s]+?)\s+\]",
                  lambda m: "[" + " ".join(m[1].split()) + "]", text) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("listings", type=Path)
    parser.add_argument("--league", required=True)
    parser.add_argument("--divine", type=float, required=True)
    parser.add_argument("--measured", required=True)
    parser.add_argument("--sale", type=json.loads, help="[base, per doubling of ask over "
                        "estimate, per e-fold of listing age]: log of the hourly rate at "
                        "which tracked listings left, see ask_for in worth.py")
    parser.add_argument("--held-out", type=Path, help="write each listing's checked estimate here")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    slots = defaultdict(list)
    with Pool(4) as pool:
        for item in pool.imap(read, args.listings.open(), chunksize=200):
            if item[0]["ex"] > 0:
                slots[item[0]["slot"]].append(item)
        jobs = [(slot, items) for slot, items in sorted(slots.items())
                if len(items) >= MIN_ITEMS]
        tables, checked = {}, []
        for slot, table, strength, ids, held, y in pool.imap(fit_slot, jobs):
            tables[slot] = table
            checked += [(i, float(p)) for i, p in zip(ids, held)]
            rank = np.corrcoef(held.argsort().argsort(), y.argsort().argsort())[0, 1]
            print(f"{slot:18} {table['items']:5} listings {len(table['mods']):3} mods  "
                  f"miss x{table['miss']:.2f}  rank {rank:.2f}  strength {strength:g}")
    for slot in sorted(set(slots) - set(tables)):
        print(f"{slot:18} {len(slots[slot]):5} listings, too few: no table")
    if args.held_out:
        args.held_out.write_text(json.dumps(checked))
    args.out.write_text(dump({
        "league": args.league, "measured": args.measured, "divine_ex": args.divine,
        "sale": args.sale, "slots": tables}))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
