"""Live waystone floors: what the trade site asks at each minimum, so the
sale cliffs and the run-or-sell line can be checked against the market.

    uv run python scripts/waystone_floors.py floors.json

34 searches through SoX's own client and governor, at the search limits.
The 2026-12-26 run is written up in docs/waystones.md; re-run after a patch
or a league and update the page. A search with 10,000 matches shows a sample
and not the real low.
"""
import json, sys, time
from pathlib import Path
from sox.cache import Cache
from sox.cli import _ggg_session
from sox.config import load_config
from sox.ggg.trade import TradeClient
from sox.net import http_client
from sox.scout import ScoutClient
from sox.valuation.trade_pricer import _median, _percentile

OUT = Path(sys.argv[1])
cfg = load_config()
cache = Cache(cfg.cache_path)
scout = ScoutClient(http_client(), cache, cfg.user_agent)
league = scout.league(cfg.league, hardcore=cfg.hardcore)
rates = scout.currency_rates(scout.prices(league.short))
session = _ggg_session(cfg, lambda s, r: print(f"  … waiting {s:.0f}s ({r})", flush=True))
trade = TradeClient(session, cache, league.value)
print("league", league.value, "divine", rates.get("divine"), flush=True)

def query(tier, corrupted=False, rarity="rare", top=None, **mins):
    mf = {"map_tier": {"min": tier, "max": tier}}
    mf.update({k: {"min": v} for k, v in mins.items()})
    return {"query": {
        "status": {"option": cfg.status},
        "filters": {
            "type_filters": {"filters": {"category": {"option": "map.waystone"},
                                         "rarity": {"option": rarity}}},
            "map_filters": {"filters": mf},
            "misc_filters": {"filters": {"corrupted": {"option": "true" if corrupted else "false"}}},
            # In exalted; brings a commodity's count under the 10,000 cap.
            **({"trade_filters": {"filters": {"price": {"max": top}}}} if top else {}),
        },
        "stats": [{"type": "and", "filters": []}],
    }, "sort": {"price": "asc"}}

CASES = [
    ("T14 rare, any", dict(tier=14)),
    ("T15 rare, any", dict(tier=15)),
    ("T15 rare, up to 2 ex", dict(tier=15, top=2)),
    ("T15 MR≥40", dict(tier=15, map_rare_monsters=40)),
    ("T15 MR≥60", dict(tier=15, map_rare_monsters=60)),
    ("T15 MR≥70", dict(tier=15, map_rare_monsters=70)),
    ("T15 MR≥80", dict(tier=15, map_rare_monsters=80)),
    ("T15 MR≥100", dict(tier=15, map_rare_monsters=100)),
    ("T15 PS≥15", dict(tier=15, map_packsize=15)),
    ("T15 PS≥25", dict(tier=15, map_packsize=25)),
    ("T15 PS≥35", dict(tier=15, map_packsize=35)),
    ("T15 PS≥40", dict(tier=15, map_packsize=40)),
    ("T15 IR≥50", dict(tier=15, map_iir=50)),
    ("T15 IR≥60", dict(tier=15, map_iir=60)),
    ("T15 IR≥70", dict(tier=15, map_iir=70)),
    ("T15 IR≥80", dict(tier=15, map_iir=80)),
    ("T15 ME≥30", dict(tier=15, map_magic_monsters=30)),
    ("T15 ME≥40", dict(tier=15, map_magic_monsters=40)),
    ("T15 ME≥45", dict(tier=15, map_magic_monsters=45)),
    ("T15 ME≥50", dict(tier=15, map_magic_monsters=50)),
    ("T15 DC≥80", dict(tier=15, map_bonus=80)),
    ("T15 DC≥120", dict(tier=15, map_bonus=120)),
    ("T15 MR≥43 ME≥31", dict(tier=15, map_rare_monsters=43, map_magic_monsters=31)),
    ("T15 MR≥55 PS≥26", dict(tier=15, map_rare_monsters=55, map_packsize=26)),
    ("T15 MR≥60 PS≥20", dict(tier=15, map_rare_monsters=60, map_packsize=20)),
    ("T15 MR≥80 PS≥20 IR≥50", dict(tier=15, map_rare_monsters=80, map_packsize=20, map_iir=50)),
    ("T15 corrupted rare, any", dict(tier=15, corrupted=True)),
    ("T15 corrupted MR≥60", dict(tier=15, corrupted=True, map_rare_monsters=60)),
    ("T16 rare, any", dict(tier=16, corrupted=True)),
    ("T16 rare, up to 60 ex", dict(tier=16, corrupted=True, top=60)),
    ("T16 MR≥60", dict(tier=16, corrupted=True, map_rare_monsters=60)),
    ("T16 PS≥25", dict(tier=16, corrupted=True, map_packsize=25)),
    ("T16 MR≥80 PS≥20", dict(tier=16, corrupted=True, map_rare_monsters=80, map_packsize=20)),
    ("T15 magic, any", dict(tier=15, rarity="magic")),
]

results = []
for label, kw in CASES:
    try:
        qid, hashes, total = trade.search(query(**kw))
        listings = trade.fetch(qid, hashes[:10]) if hashes else []
    except Exception as exc:  # noqa
        print(f"{label:28} ERROR {type(exc).__name__}: {exc}", flush=True)
        results.append({"label": label, "error": str(exc)}); continue
    prices = sorted(p for p in (l.to_exalted(rates) for l in listings) if p is not None)
    row = {"label": label, "matches": total, "n": len(prices),
           "low": prices[0] if prices else None,
           "p25": _percentile(prices, 0.25) if prices else None,
           "median": _median(prices) if prices else None,
           "prices": prices}
    results.append(row)
    print(f"{label:28} matches {total:5}  low {row['low'] or 0:8.1f}  p25 {row['p25'] or 0:8.1f}  med {row['median'] or 0:8.1f} ex", flush=True)
    OUT.write_text(json.dumps({"league": league.value, "divine_ex": rates.get("divine"),
                               "taken": time.time(), "rows": results}, indent=1))
print("done", flush=True)
