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
<b>sox watch</b> 0.1.0+1c45a59  ·  Conquerors of Wraeclast  ·  1 div = 346 ex
clipboard: powershell.exe (Windows clipboard via WSL)
copy an item in game (Ctrl+C) and it is priced here · Ctrl-D to stop
════════════════════════════════════════════════════════════════
10:33:01 <b>Corruption Hold  [Amethyst Ring]</b>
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
  mods       about <b>5.6 div</b> by the mods alone  ·  half of such items ask 1.7 div to 19 div
             <ins>x3.8  Minions have 37% increased Critical Hit Chance</ins>
             <ins>x2.5  Minions deal 22% increased Damage</ins>
             <ins>x2.4  Minions have 10% increased Attack and Cast Speed</ins>
  list at    about 15 div to sell in 3 days  ·  30 div in a week  ·  60 div in two weeks
             even odds, going by the low  ·  rough: the week price could be 20 div to 50 div
  market     low <b>8 div</b>  ·  25th <b>10 div</b>  ·  median <b>11.5 div</b>
             cheapest 10 of 213 listings, relaxed:1
             found only after widening, so these comparables
             are weaker than your item — read the price as a floor
  tighter    all 6 stats   0 listings
────────────────────────────────────────────────────────────────
<ins>total 1,947 ex (5.6 div)</ins>  ·  1 priced  ·  2 searches  ·  3/5 left (10s window)
────────────────────────────────────────────────────────────────</pre>

`mods` is a price from a rare's mods alone, which takes no search. `list at` is
what to ask for even odds of selling in the time you are willing to wait. It
follows the cheapest similar listing, or the mods price when no search found
one, and it is a rough figure either way.

## Config

Optional, at `~/.config/sox/config.toml` (or `--config <path>`):

| Key | Default | What it does |
|---|---|---|
| `league` | the index's current league | The league to price in, by full name or the index's short one (`"Runes of Aldur"`, `"runes"`). Set it when two leagues run at once: the index flags both current, and without a name sox takes whichever it lists first — the clipboard never says which league an item came from. `sox leagues` shows the choice and names the others. |
| `hardcore` | `false` | Read the hardcore twin of the current league. Applies only when `league` is unset; a named league is taken as named. |
| `status` | `"securable"` | Which listings a search reads: `securable` (instant buyout — the only prices anyone has committed to), `available`, `onlineleague`, `online`, `any`. |
| `max_searches` | `6` | API searches per item, one per rung of the widening ladder. |
| `cache_path` | `~/.local/share/sox/cache.sqlite` | Prices and API metadata. Never secrets. `pace.json` beside it counts the requests sent. |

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
session, so sox holds no credentials at all. The bulk exchange has
answered only logged-in visitors since about 2027-01-01, so currency is priced
from the game's own trades and the poe2scout index.

## What it does

| Item | How it is priced |
|---|---|
| Anything the exchange lists by name: currency, runes, essences, omens, uncut gems | in-game exchange fills, then the trade site's bulk book, then the index |
| Most uniques | poe2scout index — free, no API call |
| Cut gems (skill, support, meta) | the index when it names the gem; otherwise a trade search for that gem by name, floored at its level and quality. Its effect lines are never stat filters — a gem is one good at one level |
| Rares, jewels | trade search for "the cheapest item at least as good as yours", every mod on the item in the first search, each compared at the floor of its roll's tier — a point under your roll is the same good |
| Normal and magic bases | the same search, pinned to the base and floored at its item level. Every gear search also floors the rune socket count, and quality past the 20% a whetstone can reach |
| Waystones | a loot score, a search for a good stone or a Tier 16 (run it or sell it?), the bulk book for the rest. [What pays](docs/waystones.md) |
| Anything unidentified | trade search among other unidentified copies of the same base, tier and item level. The report says so when nobody lists one |
| Tablets, relics, charms | trade search on the mods, a tablet also on its base and uses left; a plain unit takes its bulk book |
| Anything allocating a notable | searched by the exact notable — a Megalomaniac's rolled notables, or a corrupted amulet's instill. An uncorrupted amulet's instill is never searched: the buyer can redo it, so it is not the good |

Exchange fills come first because bait listings cannot fake them, but they
must add up to a market: 5,000 ex traded and twenty units of the item. The
bulk book is read from sellers who are online in league, in exalted and then
in divine. A book holding under twenty units is skipped, since one seller
can ask anything; when both are that thin the index price is used.

Rare gear and jewels are also priced mod by mod, from tables fitted on what
listed rares ask ([how it works](docs/pricing-algorithm.md#04--price-the-mods)).
It is a rough price, typically off by about 3.5x, where the median of a search
is off by 5x. It is best between 20 exalted and ten divines. It reads junk
several times too high, and items over forty divines far too low.
The running total in `sox watch` counts a rare at this price.

The market row is a **ceiling**, not a comp: every listing returned is at
least as good as your item on every constrained axis, so the cheapest one
bounds what you can ask. The lower quartile and the median come with it,
because a single cheapest listing is as often a dump as a price. The rungs the ladder widened past print under it as `tighter` — one listing at 35 divine, or none at all, is an answer the priced rung cannot give.

## Data files

`src/sox/data/` is generated and never hand-edited:

| File | Contents |
|---|---|
| `mod_allowlist.toml` | Weighted mods: weights, archetype tags, subjects. Every other mod in GGG's trade table is searched too, at no weight, from the live table |
| `notables.toml` | Notable → stat ids, for notable-granting jewels |
| `skills.toml` | Granted skill → stat ids, for `Grants Skill: Level N X` |
| `flag_mods.toml` | Value-less mod text → stat ids, for mods with no roll. Also how the parser tells such a mod from flavour text |
| `split_mods.toml` | Mods the game prints over more than one line, so the parser can put them back together |
| `item_bases.toml` | Every base name, for pinning what a normal, magic or unique item IS |
| `base_allowlist.toml` | ilvl tiers, equipment slots, named crafting bases |
| `unique_allowlist.toml` | Build-relevant uniques with escalation thresholds |
| `tablet_mods.json` | What each tablet mod moves the ask by on each base, and its stat ids |
| `mod_worth.json` | What each mod is worth on each slot, and how asking more slows a sale |

Regenerate after a patch:

```
curl -A 'sox' https://www.pathofexile.com/api/trade2/data/stats -o stats.json
python3 scripts/resolve_allowlist.py stats.json > src/sox/data/mod_allowlist.toml
python3 scripts/resolve_notables.py stats.json > src/sox/data/notables.toml
python3 scripts/resolve_skills.py stats.json > src/sox/data/skills.toml
python3 scripts/resolve_flag_mods.py stats.json > src/sox/data/flag_mods.toml
python3 scripts/resolve_split_mods.py stats.json > src/sox/data/split_mods.toml
curl -A 'sox' https://www.pathofexile.com/api/trade2/data/items -o items.json
python3 scripts/resolve_bases.py items.json > src/sox/data/item_bases.toml
gzip -9nc stats.json > tests/fixtures/trade2_stats.json.gz
gzip -9nc items.json > tests/fixtures/trade2_items.json.gz
```

The tests compare the tables with these recorded lists, so refresh both. They
also put every mod on the site's list through a search, and fail when one is
asked for under another mod's id.

`mod_worth.json` is fitted from a file of listed rares, one JSON object a line
(the script's header has the format):

```
uv run --with numpy python scripts/fit_mod_worth.py listings.jsonl \
    --league "Conquerors of Wraeclast" --divine 325.7 --measured 2026-12-25
```

`tablet_mods.json` comes from listed tablets the same way, with
`scripts/fit_tablet_mods.py`.

The generators fail loudly rather than dropping an entry they cannot resolve,
and reuse previously resolved ids so a reworded mod cannot silently vanish.
