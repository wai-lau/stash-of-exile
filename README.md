# SoX — PoE2 item pricer

Prices Path of Exile 2 items from the text the game puts on your clipboard.

```
sox watch
```

## Install

`bin/sox` is a launcher that resolves its own symlink to find this project,
so it runs from any directory:

```
ln -sfn "$PWD/bin/sox" ~/bin/sox
```

Without the symlink, `uv run sox ...` from the project directory works too.

## Watch mode

Park a terminal on a second monitor and run `sox watch`. Copy any item in
game with Ctrl+C and its price appears, with a running session total.
It listens from the moment it launches: an item copied while the prices
load is priced once they are in, and one already on the clipboard before
that is skipped until you copy it again.
The session starts at once on the exchange snapshot it last saw, fetches
this hour's behind it and every hour after, and warns when what poe2scout
has is hours old:

<pre>════════════════════════════════════════════════════════════════
<b>sox watch</b> 0.1.0+5d4a8af  ·  Runes of Aldur  ·  1 div = 360 ex
clipboard: powershell.exe (Windows clipboard via WSL)
copy an item in game (Ctrl+C) and it is priced here · Ctrl-D to stop
════════════════════════════════════════════════════════════════
14:31:58 <b>Corruption Hold  [Amethyst Ring]</b>
  type       rare · Rings → accessory.ring   ilvl 80
  searched   as minion
             <ins>rare</ins>
             <ins>Minions have #% increased Critical Hit Chance ≥ 30</ins>
             <ins>Minions deal #% increased Damage if you've Hit Recently ≥ 20</ins>
             <ins>Minions have #% increased Attack and Cast Speed ≥ 8</ins>
             <ins>Minions deal #% increased Damage ≥ 20</ins>
  unsearched +13% to Chaos Resistance                 (widened away)
             Adds 9 to 18 Physical Damage to Attacks  (widened away)
             +23% to Chaos Resistance                 (widened away)
  coherence  4 mods cluster on minion
  market     low <b>11 div</b>  ·  25th <b>20 div</b>  ·  median <b>32.5 div</b>
             cheapest 10 of 98 listings, relaxed:1
             found only after widening, so these comparables are weaker than your item — read the price as a floor
────────────────────────────────────────────────────────────────
<ins>total 3,956 ex (11.0 div)</ins>  ·  1 priced  ·  2 searches  ·  3/5 left (10s window)
────────────────────────────────────────────────────────────────
14:32:39 <b>Honour Spiral  [Unset Ring]</b>
  type       rare · Rings → accessory.ring   ilvl 82
  searched   <ins>rare</ins>
             <ins>Grants 1 additional Skill Slot</ins>
             <ins>total elemental resistance ≥ 88</ins>
             <ins>Minions deal #% increased Damage if you've Hit Recently ≥ 10</ins>
  unsearched 13% increased Fire Damage  (widened away)
  market     low 168 ex (dump)  ·  25th <b>719 ex</b>  ·  median <b>1,798 ex</b>
             cheapest 10 of 21 listings, relaxed:2
             found only after widening, so these comparables are weaker than your item — read the price as a floor
             the low is 11x under the median — read the 25th as the price
────────────────────────────────────────────────────────────────
<ins>total 4,125 ex (11.5 div)</ins>  ·  2 priced  ·  4 searches  ·  11/15 left (60s window)
────────────────────────────────────────────────────────────────</pre>

A rare also gets a price from its mods alone, which takes no search, and
what to ask for the time you are willing to wait:

<pre>
  mods       about <b>2.3 div</b> by the mods alone  ·  half of such items ask 150 ex to 12 div
             <ins>x1.7  Minions have 37% increased Critical Hit Chance</ins>
             <ins>x1.6  Minions deal 22% increased Damage</ins>
  list at    180 ex to sell in 3 days  ·  2.6 div in a week  ·  9.3 div in two weeks   (even odds)
</pre>

## Config

Optional, at `~/.config/sox/config.toml` (or `--config <path>`):

| Key | Default | What it does |
|---|---|---|
| `league` | the index's current league | The league to price in, by full name or the index's short one (`"Runes of Aldur"`, `"runes"`). Set it when two leagues run at once: the index flags both current, and without a name sox takes whichever it lists first — the clipboard never says which league an item came from. `sox leagues` shows the choice and names the others. |
| `hardcore` | `false` | Read the hardcore twin of the current league. Applies only when `league` is unset; a named league is taken as named. |
| `status` | `"securable"` | Which listings a search reads: `securable` (instant buyout — the only prices anyone has committed to), `available`, `onlineleague`, `online`, `any`. |
| `max_searches` | `6` | API searches per item, one per rung of the widening ladder. |
| `cache_path` | `~/.local/share/sox/cache.sqlite` | Prices and API metadata. Never secrets. |

## What makes it different from an overlay

Exiled Exchange 2 is the mature PoE2 price-check overlay and better at
ergonomics. But by its own documentation you supply the judgement: "You tick
the checkboxes and relevant filters for the item yourself. Choose stats that
synergize well, this knowledge only comes from playing different build
archetypes."

SoX encodes that based on... well, [_my own judgement_](docs/pricing-algorithm.md)
(I read a few guides and try to sell stuff often, but that's about it).

Waystones get their own page — what the market pays for on a stone,
measured, and how to roll one worth paying for: [docs/waystones.md](docs/waystones.md).

## Why the clipboard

**There is no PoE2 stash API.** The OAuth stash endpoint supports only the
`xbox` and `sony` realms — GGG added `poe2` to the Character and League
endpoints and never to Stash — and the legacy `character-window` route
accepts `realm=poe2` while silently returning PoE1 data. So items come in the
way every PoE2 price-check tool takes them: the clipboard.

No login is needed. The trade API answers search and fetch without any
session, so sox holds no credentials at all.

## What it does

| Item | How it is priced |
|---|---|
| Anything the exchange lists by name: currency, runes, essences, omens, uncut gems | in-game exchange fills, then the trade site's bulk book, then the index |
| Most uniques | poe2scout index — free, no API call |
| Cut gems (skill, support, meta) | the index when it names the gem; otherwise a trade search for that gem by name, floored at its level and quality. Its effect lines are never stat filters — a gem is one good at one level |
| Rares, jewels | trade search for "the cheapest item at least as good as yours", every mod on the item in the first search, each compared at the floor of its roll's tier — a point under your roll is the same good |
| Normal and magic bases | the same search, pinned to the base and floored at its item level. Every gear search also floors the rune socket count, and quality past the 20% a whetstone can reach |
| Waystones | the tier's bulk exchange book — a stone's search caps at 10,000 matches, a commodity. A stone worth running (loot 70 up) is run, not sold, and not searched; one under that with a single total at its market cliff is searched to sell, on that total; a Tier 16 is always searched, its book being bait. What the market pays, measured: [docs/waystones.md](docs/waystones.md) |
| Tablets, relics, charms | trade search; no index covers them. A plain unit the exchange lists by name takes its bulk book instead — a rolled one is searched on its mods |
| Anything allocating a notable | searched by the exact notable — a Megalomaniac's rolled notables, or a corrupted amulet's instill. An uncorrupted amulet's instill is never searched: the buyer can redo it, so it is not the good |

Exchange fills come first because bait listings cannot fake them, but they
must add up to a market: 5,000 ex traded and twenty units of the item. The
bulk book is read from sellers who are online in league, in exalted and then
in divine. A book holding under twenty units is skipped, since one seller
can ask anything; when both are that thin the index price is used.

Rares on most slots are also priced mod by mod, from tables fitted on what
listed rares ask ([how it works](docs/pricing-algorithm.md#04--price-the-mods)).
It is a rough price, typically off by about 4x, which is as close as the search
gets.

The market row is a **ceiling**, not a comp: every listing returned is at
least as good as your item on every constrained axis, so the cheapest one
bounds what you can ask. The lower quartile and the median come with it,
because a single cheapest listing is as often a dump as a price. The rungs the ladder widened past print under it as `tighter` — one listing at 35 divine, or none at all, is an answer the priced rung cannot give.

## Data files

`src/sox/data/` is generated and never hand-edited:

| File | Contents |
|---|---|
| `mod_allowlist.toml` | Weighted mods: weights, archetype tags, subjects. Every other mod in GGG's trade table is searched too, at no weight, from the live table |
| `notables.toml` | Notable → stat id, for notable-granting jewels |
| `skills.toml` | Granted skill → stat ids, for `Grants Skill: Level N X` |
| `flag_mods.toml` | Value-less mod text → stat id, for mods with no roll to search at — and what tells the parser a numberless line is a mod, not flavour text |
| `item_bases.toml` | Every base name, for pinning what a normal, magic or unique item IS |
| `base_allowlist.toml` | ilvl tiers, equipment slots, named crafting bases |
| `unique_allowlist.toml` | Build-relevant uniques with escalation thresholds |
| `mod_worth.json` | What each mod is worth on each slot, and how asking more slows a sale |

Regenerate after a patch:

```
curl -A 'sox' https://www.pathofexile.com/api/trade2/data/stats -o stats.json
python3 scripts/resolve_allowlist.py stats.json > src/sox/data/mod_allowlist.toml
python3 scripts/resolve_notables.py stats.json > src/sox/data/notables.toml
python3 scripts/resolve_skills.py stats.json > src/sox/data/skills.toml
python3 scripts/resolve_flag_mods.py stats.json > src/sox/data/flag_mods.toml
curl -A 'sox' https://www.pathofexile.com/api/trade2/data/items -o items.json
python3 scripts/resolve_bases.py items.json > src/sox/data/item_bases.toml
```

`mod_worth.json` is fitted from a file of listed rares, one JSON object a line
(the script's header has the format):

```
uv run --with numpy python scripts/fit_mod_worth.py listings.jsonl \
    --league "Conquerors of Wraeclast" --divine 325.7 --measured 2026-12-25
```

The generators fail loudly rather than dropping an entry they cannot resolve,
and reuse previously resolved ids so a reworded mod cannot silently vanish.
