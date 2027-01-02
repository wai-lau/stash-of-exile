# How sox Prices an Item

What happens between pressing `Ctrl+C` in game and a number appearing on
the second monitor — the routing, the query, the widening ladder, and the
places it is still wrong.

> **The search is not "find my item".**
> It is *find the cheapest item at least as good as mine*. Every
> constraint is a minimum at our own value and there are no maximums, so
> every listing returned is better than ours on every axis we asked
> about. The cheapest one is therefore a **ceiling** on what we can ask —
> not a comparable sale.

## The path an item takes

```mermaid
%%{init: {"htmlLabels": false, "flowchart": {"htmlLabels": false},
  "themeCSS": ".edgeLabel rect {opacity: 1}"}}%%
flowchart TD
    clip[clipboard text] --> parse["parse — mods · properties · rolls · flags"]
    parse --> kind{item class}
    kind -- "currency · gem" --> fills{"fills ≥ 5,000 ex and 20 units?"}
    fills -- yes --> price([price])
    fills -- no --> book["exchange book (both sides)"]
    kind -- unique --> desc{"index can describe it?"}
    desc -- yes --> fills
    desc -- escalated --> build[build query]
    book -- no book --> index["index price (poe2scout)"]
    index -- "cut gem it never saw" --> build
    kind -- gear --> build
    kind -- "rare, measured slot" --> worth[price each mod]
    worth --> mods([mods row])
    mods -- "no listing found" --> ask([list at])
    kind -- "endgame · notable jewel" --> listed{"exchange lists it by name?"}
    listed -- yes --> fills
    listed -- no --> build
    build --> search[search trade2]
    search --> m{"matches ≥ 1?"}
    m -- yes --> fetch["fetch cheapest 10 (up to 30 deep)"]
    fetch --> drop["drop listings that clear our numbers only on runes"]
    drop --> stats["low · 25th · median"]
    stats -- "the low, for a rare" --> ask
    stats --> s{"sample ≥ 8?"}
    s -- yes --> price([price])
    m -- no --> widen[widen one rung]
    s -- no --> widen
    widen --> build
```

Anything not sent to the trade search is offered to the bulk exchange
first, and falls back to the index only when there is no book for it. The
ladder is a loop: a rung that finds nothing, or finds too few listings to
mean anything, widens and searches again. The first rung asks for the
whole item; six rungs maximum, one API search each, and a rung that
repeats the one above it costs none.

## Stage by stage

### 01 — Parse the clipboard

The clipboard is the only input — **there is no PoE2 stash API**. The
parser reads mods by kind (prefix, suffix, implicit, fractured,
desecrated, rune, enchant, corruption enhancement), the property block,
requirements, and flags like `Corrupted` and `Twice Corrupted`. A line
is a mod when it carries a number, the game's own kind marker
(`(implicit)`, `(rune)`), a stat verb ("cannot", "has", "grants",
"cursed"), or a value-less wording GGG's table lists; flavour text
carries none, and is dropped. So is an applied microtransaction ("Has
Skysliver Skin. You can reclaim this by shift-clicking this item."),
which the verb rule would otherwise take for a stat.

Some mods take two lines or more: "112% increased Effect of Jewel Socket
Passive Skills", then "containing Corrupted Magic Jewels". The parser puts
them back on one line, from the trade table's own line breaks
(`split_mods.toml`). Apart, neither half could be searched: The Adorned with
110% went to market as any copy, 1 divine against the 19 asked for its like.

With *Advanced Item Descriptions* on, each mod carries its roll and range
inline — `+24(20-30) to Dexterity`. That range drives roll quality, the
implicit floor, and the pseudo totals. A negative roll prints its range
unsigned — `-30(30-30)% to all Elemental Resistances` — and the sign is
restored on read: taken as written, the floor of a penalty sat above the
roll and was summed into a resistance total no copy could meet.

### 02 — Route: index or search

An index lookup is free; a search costs an API call against a shared rate
limit. Anything the index cannot describe gets searched — and anything
*not* searched is offered to the bulk exchange before the index is asked.

One rule outranks the table: an item the exchange lists **by name** is a
commodity, and the bulk book answers before any search is considered. A
plain Breachstone searched clean matched zero trade listings — the venue
was wrong, not the item — and was reported "above market — may be the
good one", advice written for gear. The name test is free: the exchange's
~780 ids are one cached call a week. A rolled magic or rare never
matches, since its name line is the affixed wording, not the plain unit
the exchange names. Waystones are the exception and keep their row below:
their book-or-search choice is deliberate per stone.

| Class | Route | Why |
|---|---|---|
| Currency, uncut gems | exchange, then index | Fungible; one price describes every copy — and the exchange book is far deeper than the handful of listings the index counts. Stage 03. |
| Cut gem (skill, support, meta) | index if it names the gem, else search by name | One good at one level. Searched as its name under its gem category (`gem.activegem` / `gem.supportgem` / `gem.metagem`), floored at gem level and quality; none of its effect lines is a stat filter, and its requirements are not capped — they follow the level. A Lineage support the index had never seen came back unpriced for want of a category. |
| Endgame (tablets…) | exchange if listed by name, else search | A Breachstone has a book. A rolled one is searched on its mods, [a tablet](#tablets) on more. |
| Waystones | exchange; search to sell, or a sixteen | A loot score, its tier's bulk book, and a search when it is worth running or a total sells. Stage 05. |
| Jewel allocating a notable | always search | Value is *which* notables; the index reports ~1 ex for all 25,000 Megalomaniacs. |
| Unique | index unless escalated | See below. |
| Rare gear | always search | Its mods are also priced one by one (stage 04), which needs no search. |
| Anything unidentified | search among the unidentified | Asked for by base, tier and item level. See [Unidentified items](#unidentified-items). |
| Magic, normal gear | always search | No index covers gear. With no search (`--no-trade`, a lockout), one scoring under 4 is called junk. |

A unique escalates from index to search when *any* holds:

- it allocates a notable, or is corrupted, or is absent from the index;
- it is one of many goods under one name: a From Nothing is worth its
  keystone and a timeless jewel the line it is of, and the index has one
  price for all of them. The jewel's number is a seed, so it is neither
  searched nor judged as a roll;
- the index has no mods for it but our copy does;
- the index price is ≥ 5,000 ex;
- it grants a skill — **no unique in the index records one**, so the
  level is invisible to its price;
- **any single roll** sits at the 75th percentile or above — on a unique
  the index prices at 3 ex or more, since at the listing floor a roll has
  nothing to multiply.

That last clause is the best roll, not the mean. A copy with one
near-perfect build-defining roll beside poor filler averages out to
mediocre, and the market does not price it that way.

A range below zero is read by its sign, so the best "(-15--10)% reduced
Attack Speed" is 10%. Where a buyer wants the reduction (charges used,
effects "on you"), the best copy is the most reduced one. So is the lowest
roll of a drawback: damage you take from blocked hits, charges used, seconds
added to a cooldown.

### 03 — Price it in bulk, from both sides of the book

Currency never reaches the item search, so nothing cross-checks the index
but the exchange: Chaos Orb sat indexed at **17.6** against a market that
says 32.5. The exchange answers first — the index prices only what the
exchange cannot.

**The game's own fills come first.** poe2scout snapshots the in-game
Currency Exchange hourly, and a fill cannot be faked: an offer nobody
takes never appears there. Masterwork Rune's trade-site book was 748
one-unit "1 Exalted for 1" bait listings while 38,000 ex of the rune
actually changed hands near 260 — and every fill on that exchange is an
instant trade. Below 5,000 ex of turnover the figure is pair noise
(281 ex of one omen "traded at 36"), and the trade-site books answer
instead. For a dear item the exalted floor is no floor: one Hinekora's
Lock is 500,000 ex, so ten of them cleared it a thousand times over while
the snapshot said 1,395 div and the board asked 1,643. Ten deals are not
a market, so the floor is also **twenty units' worth** — for anything
under 250 ex that is the exalted floor, for anything dearer it is the one
that bites.

A watch session does not wait on the snapshot: it starts on the last one
the cache holds, however old, asks poe2scout for this hour's in the
background — and every hour after, a session running for days on the
snapshot it fetched at startup being how one came to price off figures
three days old — and takes each answer between items, reprinting the
divine rate when it lands, since the rates hang off the same figures. Each
snapshot carries its own timestamp, and past three hours it is stale:
the session says so when it starts on one or a refresh lands one, and
the fills stand aside — the trade-site books are live, and price
instead until poe2scout catches up. Its snapshots stopped for a day on
2026-08-27, and a fresh fetch of a day-old snapshot is a day-old price.

Those books are read from **sellers online in league** (`onlineleague`) —
measured against the alternatives. `any` is where bait lives: the omen
showed 8,417 listings at `any`, a wall of offline 1-ex ghosts over a
~6 ex online market. `securable` (instant buyout) empties the core books
outright — the divine ask book held zero offers there. An offer from a
seller who is present is one you can actually take.

Both ends of a book are junk. The ask book for one Divine Orb opens with
a few tiny trap offers at 1 ex — 59 units of the 18,520 in the book —
and the dearest offer, at 11,000 ex, is not a price either, so `min()`
is never used. Depth is what separates them: a stock-weighted tenth
percentile steps over the traps and lands at 400 ex, where the market's
real depth begins. Read against the bid at 301, the midpoint prints
360.5.

| Decision | Rule | Why |
|---|---|---|
| The statistic | `stock-weighted 10th percentile` | The ratio at which cumulative *stock* first reaches a tenth of the book. Counting listings would let a hundred one-unit dumps outvote a seller holding ten thousand. The 1-exalted divine offers are 0.3% of that book, so a tenth clears them and lands where the market is. |
| The price | `(ask + bid) / 2` | Neither side alone is a price: divine asked 420 and bid 301 while every other source said 358 — the midpoint said 360.5. The bid book is the same market read the other way round (sellers of exalted who want this item), so its units-per-exalted ratio inverts. |
| No bid side | `ask alone` | Most cheap currency has no buyers at all — 1,303 sellers of that omen and not one bid — and there the ask is the only evidence there is. |
| A crossed book | `read again in divine, then the index` | The bid is above the ask: one side is bait, and the book does not say which. |
| A thin book | `read again in divine, then the index` | Under 20 units a book cannot support a price. |
| Sub-exalted prices | `bundles divide out` | One exalted for 40 Scrolls of Wisdom is 0.025 each. A bundle is how a price below one exalted is expressed at all. |
| The rate table | `divine, chaos repriced` | Prices and the rate that renders them must come from one book. Reading a Divine Orb off the exchange while converting it with the index's rate printed it as `1.12 div` — the same orb measured twice. |
| Coverage | `~780 ids, 14 groups` | Currency, runes, essences, omens, fragments, gems — and waystones, which the index does not price at all. Gear, jewels and uniques have no book, and that is the signal to fall back to the index. |

No market survives a crossed book: anyone could buy at the ask and sell at
the bid forever. On Preserved Cranium every one of the 100 offers on the
cheapest page read "1 Exalted for 1 Cranium", so the ask returned 1 against
a real 500 ex bid, and the midpoint printed 250 for an item the index
prices at 3,449.

A thin exalted book sends the item to its divine one because dear items do
not trade in exalted: Khatal's Rejuvenation held 9 units at 10 ex while the
divine side said 908. A divine book under 20 units is no market either, and
the index answers. A deep exalted book is never compared with the divine
side, which on every cheap item is a wall of lazy one-divine asks: any size
comparison handed a ~6 ex omen to the wrong book at 362. The gate is sound
only because of what sits in front of it. Fills catch the deep-bait class,
and online status keeps ghosts out of the depth it measures. Divine itself
is exempt: against itself the query says nothing, exactly as exalted's does.

Every endpoint gets its **own rate governor**. Search answers
`trade-search-request-limit` at 5:10:60, fetch answers
`trade-fetch-request-limit` at 12:4:10, the exchange answers
`trade-exchange-request-limit` at 5:15:60 — and the `-state` counters
show they are separate budgets: a search's count does not move across
fetches. A governor holds one rule set and one request history, so one
shared between search and fetch charged every fetch to the search window
and gated each call by whichever endpoint answered last — half the
searches GGG allows, spent pacing the wrong thing. The session keeps a
governor per endpoint, keyed by the trade2 path segment.

The governor also **takes GGG's count over its own**. The limit is per IP,
and the `x-rate-limit-ip-state` header (`hits:period:restricted` per clause)
counts what a local history cannot see: the trade site open in a browser or
an overlay. The `30:300` clause has a penalty of 1,800 seconds. Of every
clause of five or more, sox leaves the last call unspent, so `5:10` is four
searches in ten seconds. Each response reconciles the history to the
server's count — padding hits it missed just outside the next shorter
window, where the server says they are not — and a restriction in progress
is waited out rather than earned twice. The watch status line prints what
the tightest clause has left. A lockout longer than a minute — the `30:300`
clause hands out 1,800 seconds — is never slept: the call is refused,
nothing queues behind it, and every copy is priced with what is left (the
index, the bulk book, a waystone's loot score) while the status line counts
the lockout down. The exchange locks out the same way: a refused book leaves
the index price standing, and the report prints `exchange down, 1 min left —
priced without it`.

The **exchange is closed to visitors**. Since about 2026-12-29 it gives
everyone without a login a 401, other price checkers included, while item
searches work as before. sox has no login, so the divine and chaos rates then come
from the game's own trades, however old, and else from the index. It says so
once on the screen and under each item whose book was not read, and asks again
after an hour (five minutes when the site only failed to answer). What is lost is
the book of whatever trades too little for its fills to be a price, and of every
waystone tier, which neither the fills nor the index have. Any other source
that fails at the start is replaced by its last answer on disk.

Should poe2scout stop too, the game's trades can be read from GGG itself, without
a login: `https://web.poecdn.com/api/currency-exchange/poe2/<hour>` holds every
pair traded in that hour (4,000 of them for the league on 2027-01-01, no
waystones). It names items by their game files, so a list of names would be
needed first.

What every endpoint has used is **kept on disk**, in `pace.json` beside the
cache, and each run starts from it. The limit is per IP and every `sox price`
is a process of its own: started knowing nothing, a row of them each sent one
search blind, and on 2026-12-28 that went over the `30:300` clause and
locked the search for half an hour. A request is counted under a file lock
before it leaves, so two runs at once cannot take the same place, and a run
started during a lockout says so without asking. Another program draws the
6-hour window from this file, so `tests/test_pace.py` holds its format.

Static ids are cached for a week, books for six hours.

Books are league-scoped, and so is the index. `league` in the config
names the league to price in. Without it sox takes the first current
**softcore** league the index lists, and `--hardcore` its hardcore twin.
The index marks hardcore three ways, none of them consistently, so all
three are checked. Two softcore leagues can be current at once, and then
only the config can say which is yours: `sox leagues` names them. With
`--no-trade` there is no exchange either: everything falls back to the
index, and a rare on a measured slot to its mods.

| Output row | Printed when |
|---|---|
| `exchange 32.5 ex (1,303 offers, 18,520 in stock)` | Always; the bracket only on a book's price. Depth is the evidence, not a listing count. |
| `bid 301 · ask 420` | Both sides exist. The spread is the honest width of the answer. |
| `ask only — nobody is bidding for these` | The book has offers but no bids. |
| `the game's own exchange — 84,602 ex of it traded in the last snapshot` | The price rests on completed in-game trades, not listings — the one measurement bait cannot touch. |
| `the item search capped at 100,000 and reads a sample — this is the bulk book instead` | The search matched 100,000 or more. |

Past 100,000 matches the trade engine sorts only a kept sample. Measured
when the cap was still 10,000, before 2026-12-30, tier 15 and up floored at
3 ex while its own subsets floored at 1 ex and at 1 transmute. A capped
search has therefore described a commodity, and its bulk book answers
instead. With no book, or on a Tier 16 waystone, the search's answer is
kept, marked `every search past the cap reads a sample`. A Tier 16's floor
goes further: it is asked again for nothing dearer than the low just found,
until the answer fits. Without that, sixteens read from 73 ex on a day when
7,700 of them asked 40 or less.

### 04 — Price the mods

A rare is worth what its mods are worth on its slot. The same roll pays
differently on a helmet and on a ring, so every slot has its own table,
`src/sox/data/mod_worth.json`: what having the mod multiplies the price
by, and how much more a bigger roll adds. Defences, DPS, item level, a
corruption and a fractured, crafted, desecrated or tier 1 mod have
figures of their own. So do quality, rune sockets and having runes in them,
as far as at least 15 of the slot's listings have them. Those say what such
items ask, not what adding quality to one would earn.
The base's name and what it gives by itself have no figure: on about 8,000
rares picked at random, prices were no better with one (2027-01-01). They did
look better on the whole set, but only because part of it had been gathered
per base at a set price.
The product is the `mods` row, and it costs no search.

The tables are fitted on about 16,200 rares listed in the first days of
1.0, all mods of a slot at once, so a mod is not paid for the company it
keeps. Each check leaves out every item of the sellers it is judged on.

Two limits hold at the ends. A rare with nothing to it still asks
something, so under about 40 ex the mods move the price by a seventh of
what they say. And no estimate passes the dearest asks of its slot, the
top one in two hundred: a near-perfect crossbow once multiplied out to 24
million exalted, on a slot whose dearest listing asked 330,000.

| 353 rares, minutes after listing | Mods, one by one | Search, median | Search, low |
|---|---|---|---|
| Typical miss | 3.5x | 5.0x | 8.0x |
| Order against the asks (1 is perfect) | 0.68 | 0.50 | 0.52 |
| Typical miss, asking under 20 ex | 6x | 5x | |
| Typical miss, asking 20 to 75 ex | 2x | 5x to 6x | |
| Typical miss, asking 75 ex to 10 divines | 2x to 4x | 4x to 5x | |
| Typical miss, asking over 10 divines | 7x to 11x | 5x to 14x | |

The first row counts each price band as often as it is really listed. The
mods are the better guess up to ten divines and put items in a better
order. Past that both read far too low.

The price level is set only on listings drawn at random inside their price
band. Until 2026-12-26 it also counted 8,400 that had been picked at a few
set prices, which put junk 11x off and the dearest items 16x.

Of two items on the same base at the same price, the mods also name the
one that leaves first 66% of the time. The row prints the range half of
such items fall in, names the mods that move the price most, and lists
the mods it has no figure for as `not counted`. Nobody lists a rare claw,
flail or axe, so those have no table and show the market row alone. So does an
unidentified rare: its mods are not known, and none of the listings behind the
table was unidentified.

The running total in `sox watch` counts a rare at this price, found in
the market or not, and everything else at its price row.

#### What to ask for the time you will wait

Listings looked at again and again show how fast they leave. Asking twice
as much slows a sale by a fifth to a third, and a listing slows down by
itself as it ages, so patience is worth a lot. The `list at` row turns that
around: the ask that gives even odds of being gone in 3 days, a week or two
weeks.

It follows the low, the cheapest listing the search found, and only falls
back on the mods' worth when there was no search or nothing was found. Of
536 rares followed after sox had priced them, 119 left, and the low told
which ones would go far better than the mods did. It also beat the 25th
percentile, even where the low was one seller dumping. The mods' own column
rests on 8,058 listings, 505 of which left. None of the 536 was followed for
more than 48 hours, so the week and two-week figures extend the curve past
what was watched. Tested on later days (2026-12-31): of 110 of them watched
from day 2 to day 6, 20 left and the curve expected 20.6. For the mods'
column, 351 of 3,036 left and it expected 368.

| Gone within (even odds) | Ask, against the low | 90% range | Ask, against the mods | 90% range |
|---|---|---|---|---|
| 3 days | 2.0x | 1.6x to 2.7x | 0.59x | 0.36x to 0.84x |
| 7 days | 4.3x | 3.1x to 6.4x | 1.9x | 1.5x to 2.5x |
| 14 days | 8.0x | 5.1x to 14x | 5.2x | 4.0x to 6.3x |

The ranges are wide, so the row gives round figures and says how far off the
week's price may be. No ask goes past 8 times the low or 16 times the mods'
worth: past that the listings followed say nothing more.

- **Low and mods far apart.** On about one rare in five the mods are worth
  over 64 times the low, nearly half the time after the search had widened
  three times or more. Too few of those left to side with either price: 8 of
  42 asking near the mods' worth, where the low expected 6 and the mods 15.
  The row then names the mods' price for a week too, and says to try it
  first. A price can come down later; a sale cannot be undone.
- **Capped searches.** Past the site's cap the low comes from a sample. Of 26
  such items 9 left where 4 were expected, so there the row reads a little
  too cheap.
- **Sold or taken down** looks the same from outside, so the real odds are a
  little worse.

Until 2026-12-27 the row went by the mods alone, and its curve held a
listing's age still while the forecast let it run.

#### The score, for what has no table

Magic and normal items, and rares on a slot with no table, keep a
hand-set score. It does not decide whether to search. It words the
answer when there is no search (`--no-trade`, or a lockout): an item
under the threshold is called junk. The threshold is 4, and 6 for a rare
under item level 80.

| Contribution | Range | Rule |
|---|---|---|
| Mods | `3 / 2 / 1 each` | 3 build-defining, 2 strong, 1 supporting; weight-1 mods total at most 2. |
| Coherence | `0 … 3` | One point from the fourth mod for one buyer, one more per mod after it. |
| Open affixes | `0 … 1` | Magic only, beside a build-defining mod or a mod score of 4, and never on a corrupted or mirrored item. |
| Base, rare | `0 or 1` | A single point when the base's own score reaches 4. |
| Base, magic and normal | `added whole` | ilvl 82+ is 3, 81 is 2, 80 is 1. A named base adds 1 or 2, a rune prefix 2 more, and a base to avoid takes 3 off. |

Two rules went when they were measured on 10,467 listed rares. Open slots
used to add points; a rare with one open slot asks 0.81 of what its mods
add up to, and with two 0.67. Coherence used to pay from the second mod;
two mods for one buyer ask 0.91 of their sum, three 1.04, four 1.24 and
five or more 1.26.

The allowlist's weights still order the search. Every other mod in GGG's
trade stats table is searched too, at weight 0: in the first rung, tagged
by the same rules so it coheres with the mods serving its buyer, and
widened away by class first and weight second. Map and monster wordings
are refused, because a waystone's mods are difficulty and are searched
through its totals.

#### Coherence: does one buyer want the whole item?

Coherence is the clustering of mods onto one buyer archetype, and it
decides *which stats get searched* in the next stage. The report names a
cluster from four mods up, where it starts to raise the price. The
item's own defence type votes: an Energy Shield chest is an ES item
before a mod is read. Generic value never elects the buyer: a resistance
mod's "elemental" tag once let three res rolls crown an elemental buyer
on a minion ring — widening then dropped the minion mod its 5-49 div
comparables shared — so a defence-tagged mod votes only within the
defence family, and the umbrella groups every build pays into (defence,
resistance, life) are not electable at all.

| Archetype | Votes | |
|---|---|---|
| es (energy shield) | 3 | dominant |
| spell | 1 | not a cluster |
| resistance | 1 | not a cluster |

Two ES mods plus the chest's own vote. Counts tie constantly — a hybrid
weapon with two elemental mods and two physical ones is 2–2 — so ties
break on **summed weight**: two build-defining mods describe a buyer
better than one build-defining and one supporting. If the weights tie
too, the item genuinely serves both and claiming either is worse than
reporting no cluster.

### 05 — Build the query

Coherence decides *which* stats to search on. This is the judgement the
mature overlays leave to the player.

The search reads instant-buyout listings (`securable`), the only prices a
seller has committed to; `status` in the config widens that. The exchange
books above are the opposite case, with nothing at `securable`.

| Filter | Bound | Rule |
|---|---|---|
| Category, rarity | `exact` | Every rarity searches itself — a rare and a normal of the same base are different goods. |
| Name, base | `exact` | A unique by its name and base, a normal or magic item by its base, a gem by its name. No rung drops them. A rare pins neither. |
| Item level | `min` | **Only on a normal or magic base**, where the level is the good itself — and as a floor, since a higher level rolls everything a lower one can. Pinned exactly, a Bloodstone Amulet with Spirit and +1 minion skills found nothing at four rungs while every ilvl-40 copy was at least as good. A rare is bought on its mods and a unique on its roll, so neither carries the filter at all. |
| Quality | `min` | On a gem at any value. On everything else **only above 20%**, which is what a whetstone can reach. |
| Gem level | `min` | A gem is one good at one level, and the level is what separates the copies — a higher-level copy is at least as good. The gem is searched by its name line: the base allowlist carries no gem, and without the name the query is every support gem in the game. |
| Requirements (str, dex, int) | `max` | A cost: an item demanding less is a comparable. Never the level, nor on a named unique. |
| Defences (ar, ev, es, ward, block, spirit) | `min` | The displayed total, runes removed, at the mods' floor rolls. A unique keeps its actual rolls. |
| DPS | `min` | Total only, **runes removed**, the same as the defences. Not pdps/edps: splitting it pins the damage source. |
| Granted skill | `min` | At its own level. Exempt from the widening ladder. |
| Pseudo totals | `min` | Summed at each contributor's *floor*, from the item's own lines — the ones that open with the roll. A line that opens with its subject is that subject's: "Minions have +25% to all Elemental Resistances" was summed three times into a Ruby Ring's total and the ring priced as an 89-resistance minion ring at 40 divine. A buyer filters total resistance, not its sources. A stat GGG totals is **always** searched as that total and never as its mods: two filters ANDed are stricter than the sum they make, so searching them apart narrows what the total exists to widen. A total that serves no buyer of this item is still searched, behind the archetype: defence totals (resistances, life) are generic value every buyer pays for and outlive the mods serving some other buyer, while an off-archetype attribute total — the Intelligence that once moved a 3ex quarterstaff to a 50ex median — sits at the very back and is dropped first. |
| Explicit mods | `min` | The floor of the roll's own range; on a unique, the actual roll. Several numbers in one mod: their average. See below. |
| A drawback | `max` | At most ours, where less is better: damage taken from blocked hits, charges used, seconds to a cooldown. |
| Attack speed, accuracy, crit | `min` | A weapon's own stat, or the wearer's anywhere else. Flat defences: the armour's own, or the wearer's. |
| Implicits | `min` | The *floor* of the range: it comes with the base, and the buyer wants the base. Charm slots at ours, as a second one is paid for. |
| A wording the item carries twice | `min` | An Iron Ring's implicit and its Flaring prefix are both "Adds # to # Physical Damage to Attacks". With no pseudo to total them — the trade table has none for damage — each is searched under its own group id at its own bound: the prefix at our roll, the implicit at its floor. |
| Waystone | `min` | Tier and tooltip totals. Searched to sell, or on a Tier 16. See [Waystones](#waystones) below. |
| Corrupted, sanctified | `= No` | Only when ours is neither. Once touched, the whole market is comparable again. |
| Rune sockets | `min` | A floor like the defences: a listing with fewer sockets is a worse item wearing our numbers, whatever else it shows. Counted from the "Sockets: S S" line — a meta gem's G sockets are not rune sockets. |
| Attacks/sec, crit | — | Traded off against damage rather than added to it. |

An explicit mod is asked for from the floor of its range, as a point lower is
the same good at the same tier. Measured on a five-mod ring: minimums at the
exact rolls matched 0 listings (every near-copy rolled a point under somewhere;
leech 7.76 against 7.81) and the ladder fell through to a 1 ex junk floor,
while the same-tier market sat at 3–20 ex. A mod with two or more numbers is
asked for at the average it has, because the range of the average is not known.
A unique has no same-tier near-copy, only a worse one, and the roll is what
escalated it, so its actual roll is asked for.

Quality under 20% is no difference, since a whetstone takes any listing
there. Past it, quality cannot be bought. The filters file armour, evasion,
energy shield and physical damage as if at 20%, so our floors are restated
the same way, and without a quality floor the extra (what an "Exceptional"
prefix marks) would be priced at nothing. Ward, block and spirit are
compared as shown.

A unique keeps its rolls because they are all that separates two copies. All
copies need the same attributes, so it sends no requirements.

The required level follows the mods, not the base, and a level the buyer is
past costs nothing. A Bloodstone Amulet with Spirit and +1 minion skills
searched at "level ≤ 36" found nothing at four rungs.

#### Unidentified items

An unidentified item is compared only with other unidentified copies
(`identified = No`) of its rarity and base, since its mods are not known.
Two floors go with that: the tier behind the word, as in "Unidentified
(Tier 5)", and the item level. The tier is most of the price. On 2026-12-28
the ten cheapest unidentified rare rings asked 1 augmentation at any tier and
1 to 5 chaos at tier 5.

When fewer than three are listed, the item level is given up first and the
tier second, and the report calls the result a floor. Three listings are
enough to stop here, where other items need eight: the next step would
compare a tier 5 item with tier 1 ones. When nobody lists the base at all, the
report says `not traded unidentified`.

A waystone is asked for by its own tier alone, and falls back on that tier's
bulk book, except a sixteen. A unique's name is not shown until it is
identified, so its price is that of any unique on the base.

#### Waystones

A plain stone is a commodity, and the bulk book of its tier prices it. What
separates one stone from another is its tooltip: every modifier carries a
fixed loot line, and the tooltip sums them into item rarity, pack size,
monster rarity, monster effectiveness and drop chance. Four of the five make
the loot score:

`0.9 × monster rarity + 0.9 × pack size + 0.6 × effectiveness + 0.7 × item rarity`

The weights are the loot each total is expected to add, worked out from the
1.0 game data. Under 50 reads reroll, then 50 run it, 70 juice it and 90
chase, in grey, blue, yellow and orange. A `danger` line names the modifiers
that kill the player, one per row in red: lower maximum resistances,
penetration, extra chaos, less recovery, no damage, Marked for Death. The
merely risky ones are counted in a dim row, since most of every stone is
risky.

The search is for selling. A stone from 70 is searched for its sale price,
which stands beside the score with `run it` up to a quarter of a divine and
`sell it` above. A dear stone drops hardly more than one for a chaos orb, so
it is worth more sold. Under 70, a stone with one total at its market cliff
(monster rarity 60, pack size 35, item rarity 60, effectiveness 45, drop
chance 120) looks good and is not. It is searched too, and the loot row says
which total sells it.

Both are searched on their tier and every loot total they have. When nothing
as good is listed, fewer are asked for: the totals at their cliff, or the two
that score most. When that finds nothing either, the book of its tier is
reported as the floor.

A sixteen is searched whatever it scores and never priced off its book, which
has been bait: 63 stones from one idle account at 1 ex, under real asks from
70. When nothing as good is listed, its floor is the cheapest of its tier.
What the market pays for each total, measured 2026-12-26, is in
[waystones.md](waystones.md).

#### Shields, and filters that stand in for mods

A shield is searched as the type its base name gives: tower shield, crest
shield or targe. The site's "Any Shield" also returns foci and bucklers.

Anything covered by an equipment filter stops being a stat filter, or it
is asked for twice. Stat ids are group-scoped: `implicit.`, `enchant.`
and `explicit.` are different tables for the same numeric stat, and
asking the wrong one silently matches nothing. The explicit id does find
fractured, crafted and desecrated mods.

Movement speed is asked for as the site's total: the affix, a corruption
and the base's own together. A speed that only the base gives is not asked
for, like most of what a base gives by itself. The report lists those mods
as unsearchable.

`tests/test_every_mod.py` runs every mod on the site's list through the
search, and one listed example of each mod on each slot. A mod asked for
under another's id, with a number the listing itself fails, or left out
without a word turns it red.

#### The site's limit on one search

Since 2026-12-30 the trade site refuses a search it finds too complex, and
more is allowed only with a login. Measured that day, a search may cost 15:

| Part of the search | Cost |
|---|---|
| Each filter or stat | 1 |
| Each group of filters, such as requirements or equipment | 1 more |
| A count group ("at least one of these stats") | 2 more |
| A name, a base, a price limit | 1 each |

What the item is comes first, and its mods share what is left. When they do
not all fit, the weakest is left out and listed as `over the filter limit`.
That cost 2% of 900 rares a mod or two in the first rung, and at least four
mods were left. Later rungs all fit.

A mod the site files under several ids is asked for by one id where the
slot's listings carry only that one: Spirit on a chest, for example. Asked by
both it would cost 4.

### 06 — Widen until the sample means something

**Minimums are never lowered** below the roll's own tier. Searching under
the tier asks what *worse* items are worth, which answers a different
question and drags the price down. Widening drops whole filters instead,
in a fixed survival order, front kept longest: *identity* (unique flags,
and notables the item rolled — a Megalomaniac's cannot be changed), the
*archetype* totals and mods the dominant buyer filters on, *a corrupted
amulet's instill* (locked in, so it is bought with the item — but not
identity; an uncorrupted amulet's instill can be redone by the buyer,
and is not searched at any rung),
*generic value* (defence totals and mods every buyer pays for — and
movement speed, which every boots buyer filters on first), and
*unrelated* last — a mod serving some other buyer, like attack damage on
a minion ring, constrains the comparables while describing nobody who
would buy this item, and is the first thing given up. A defence family
(es, armour, evasion) names what an item *is*, not who buys it: under
one, a build-defining mod is the only line that names a buyer and leads,
and the defence rolls are generic value — two unlisted ES rolls on an
amulet had made its +3 minion skills "unrelated". With no cluster there
is nobody to be unrelated to and rank alone decides, a total ranking as
its heaviest feeder, ahead of a lone roll of the same weight — and one
rank higher when three or more rolls feed it: 107 resistance over four
lines on a belt had ranked as a single weight-1 roll, under a weight-2
minion enchant, and the ladder kept the enchant and priced a 2-divine
belt at 1 ex. Within a tier a
desecrated mod leads whatever the weights say — it was bone-crafted onto
the item on purpose, the strongest buyer signal the item carries: on a
minion ring the desecrated minion mod is what its 5-49 div comparables
shared, while the weight table preferred the fire roll beside it. Then
weight, then roll quality, then the game's own mod tier. One judge names
the buyer for the whole order — read from every mod the item carries,
including the ones riding an equipment filter or summed into a total,
which are not stat filters but are what says who the buyer is. Judged
from the leftovers alone, ES boots whose two ES mods rode the filter and
whose resistances rode a total looked like movement speed and a
shock-duration roll, no cluster, and the junk roll outlived 80% of
resistance to rung 3: 42 listings at 5 ex.

| Rung | Stats kept | What remains |
|---|---|---|
| 0 | all | The whole item at your own rolls, as far as the site's limit allows. Tagged `exact`. |
| 1 | 4 | The weakest cohering mods fall away first. |
| 2 | 3 | ⋮ |
| 3 | 2 | ⋮ |
| 4 | 1 | One stat left. |
| 5 | 0 | Category, rarity, requirements and the equipment totals. Skipped on a rare whose mods have a price. |

On an item with four stats or fewer the first two rungs are one search, and
the repeat is skipped.

The last rung finds a bare base, not your item. Over the 28 rares it
priced, the real ask was typically 64 times off on weapons and over a
thousand on armour, where the mods one by one were off by 4 and 6. So a
rare with a table stops at one stat and shows its `mods` row instead. The
rung stays for everything else: a craft base keeps its item level there,
and a notable jewel keeps one notable.

A rung is accepted the moment its sample is *firm* — at least 8 matches.
Fewer than 8 is kept as a fallback but the ladder keeps going; fewer
than 3 is labelled `!! GUESS` in the output.

### 07 — Filter the listings, then take statistics

The cheapest 10 listings are fetched, reading up to 30 deep when drops
thin the sample. A listing that clears our floor — defences or DPS —
*only* because of its socketed runes is discarded: the buyer sockets
their own, so it is a worse item wearing our numbers. On one Forgotten
Warden, 20 of the first 30 matches were rune-inflated.

From what survives come three numbers: the low, the 25th percentile and
the median. When one listing sits far below the rest (`low × 10 <
median`), it is one person dumping, not the market. The row marks it
`low 1 ex (dump)`, dimmed beside the two lit prices, and the line under the market
block says how far under the median it sits. Rares that left within a day
had asked about 1.4 times the median and 5 times the low, so undercutting
the low gives an item away.

The sample size is reported as confidence, and a weak one is printed
*above* the number rather than under it — buried as a footnote, the
number gets believed anyway.

| Matches | Confidence | What is printed |
|---|---|---|
| ≥ 8 | firm | The ladder stops here — this rung is the answer. |
| 3 – 7 | thin | `!! THIN` — kept as a fallback while the ladder keeps widening. |
| < 3 | very-thin | `!! GUESS … this is NOT a price`. With three results the cheapest is easily a mispriced outlier: a quarterstaff worth ~3 ex once reported 320 ex. |
| 0, every rung | — | `no comparable listing`: nothing at least as good is listed. Flagged, never zeroed. |

A price found only after widening carries its rung in the output, and
the comparables behind it are weaker than the item — that price reads as
a floor rather than a ceiling. The rungs above it print under the market
row as `tighter` — how many stats each asked for, how many listings
matched, their prices — because a rung too thin to price on is still an
answer about this item: a belt's rung 2 found one listing at 35 divine
and the report had priced it off 3,087 at 1 ex without a word about the
one. Nothing at all is listed too. Results are cached under a hash of the
query, so re-copying the same item replays the answer and costs no API
call.

## Reading the output

<pre>Corruption Hold  [Amethyst Ring]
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
  tighter    all 6 stats   0 listings</pre>

The `mods` and `list at` rows are a rare's, on a slot that has been measured.
With `--no-trade` the market row reads `not searched — go by the mods above`.

The title is painted in the game's own rarity colour — yellow rare,
blue magic, orange unique, white normal — and the `type` row says the
word, since colour does not grep.

The blue lines under `searched` (underlined here) are the query itself.
The first names the market the search is scoped to — the rarity, and the
name and base when they pin, so a unique searched by name says so:
`Oaksworn · unique · Sigil Crest Shield`. Then a granted skill at its own
level, and the equipment filters, each with the mods it was built from —
`energy shield ≥ 125 from +34 to maximum Energy Shield, 42% increased
Energy Shield` — since those mods are searched through the displayed total
and would otherwise appear in neither list. Then each stat filter the
priced rung sent, with the floor it asked at: the pseudo sums among them
(`total dexterity ≥ 20` is a +24 roll at the floor of its range). On an
item with a dominant archetype the row reads `searched as minion` first —
the buyer the whole widening ladder is ordered around, named from the
item's own mods so it holds at every rung. An item that serves no single
buyer shows the query alone. `unsearched`, bright red in the
terminal, is the rest of the item — the mods the price does NOT account
for: `(widened away)` means rung 0 asked for it and the rung that priced
had dropped it, `(unsearchable)` means no filter exists for it at all: GGG's own
table lacks the wording. A mod the allowlist merely never weighted is still
searched, and one without a number (`Immune to Chill`) by its id alone. `(re-instillable)`
marks an uncorrupted amulet's instill, which the buyer can redo. A
waystone or a gem has no such rows: it is searched by its totals, or by
its name. The market prices are lit amber (bold here), and the market row
comes late because the rows above it explain how the number was reached.

## Caveats

Ordered by how likely each is to hand you a wrong number.

### Nothing cross-checks the exchange either

**unvalidated.** The index drifted — 26.5 ex on an omen the book sold
at 1, 17.6 on a Chaos Orb the book says is 32.5 — precisely because
currency never reached the trade search and nothing contradicted it.
Bulk pricing fixes that reading, and inherits the same shape of risk:
the tenth percentile and the ask/bid midpoint are chosen constants,
checked against a handful of live books. A tenth clears the trap offers
on a book 18,520 units deep; on one barely past the
twenty units a book needs, it can still land on a single seller.

### Uniques still price off the index, unchecked

**sharp edge.** The exchange carries only what trades in bulk. A unique
that does not escalate takes its index price with nothing to contradict
it — the same position currency was in before the book was wired up.
The escalation rules in stage 02 are what limit the exposure, not a
second source.

### The trade item-search cannot price stackables

**known wrong.** Sorted by price ascending, *Divine Orb* — worth
~360 ex — shows listings of "1 exalted" for a stack of 10. The bottom of
the item search is junk for anything stackable, which is why bulk items
are priced off the exchange book instead and why the item search is not
a fallback for them.

### Tablets

A rare is searched without its base, Time-Lost jewels aside. On a tablet the base is
most of the price, so it is always asked for. A used tablet is another good
than a full one, so the uses left are asked for too, and no rung drops them.
Measured on 2026-12-28, the ten cheapest of each, in exalted:

| Tablet | All ten uses left | Used |
|---|---|---|
| Magic Irradiated | 34 to 51 | 10 to 20 |
| Magic Ritual | 75 to 102 | 17 to 119 |
| Magic Overseer | 10 | 1 to 9 |
| Rare Irradiated | 17 to 34 | not measured |
| Rare Ritual | 85 to 153 | 17 |
| Rare Abyss | 170 to 255 | 38 (six uses or more) |

Before that, every rare tablet was held against all rare tablets together,
whose cheapest ten ask 17. A used one is only held against used ones with at
least as many uses: the full ones filled the site's 10,000 results and hid the
cheaper used ones. A unique has its own number of uses and gets the floor alone.

The mods change the map, not the player, so no build says which of them a buyer
wants. What each one moves the ask by is fitted per base instead, on 3,128
listed full tablets spread evenly over the price range (`tablet_mods.json`),
and widening gives up the least of them first. Rerolling favours more than once
makes a rare Ritual: all 36 in the sample asked 7 divine or more, where a plain
one asks 85 ex. Checked on the same sample, the cheapest tablets that keep
those mods line up with the ask at 0.3 to 0.6, by base, where the base alone
gives every tablet one answer. Temple is the weakest. "20% reduced" is
filed as -20 on the site, so there the filter is a maximum. A mod too rare to
have been measured is given up first.

A mod is asked for at the roll in hand. Gear asks for the floor of the roll's
range, since a point less at the same tier is the same good, but a tablet mod
has one tier and that floor is any roll of it. Priced both ways on 16 rares
(2026-12-28), the cheapest match was typically 0.43 of the ask at the floor and
0.76 at the own roll, and missed by a factor of 1.9 against 1.6.

### Time-Lost jewels

Their mods read "Notable Passive Skills in Radius also grant ...", which the
filter against passive tree text used to shut out: of 220 such mods on 65 saved
jewels, 211 were never searched, and every jewel read as 1 exalted. On four
priced live on 2026-12-28 with every numbered mod matched, the cheapest asked
170 to 13,055.
The base is asked for as well. It changes nothing while several mods are, and
keeps other colours out once one is left. An ordinary rare jewel needs no base:
nine of nine had the same cheapest price with it and without.

### Relics and trial keys

A relic's mods are a table of their own on the trade site, so "Movement Speed"
on a relic is another stat than on boots. They are asked for by those ids, at
the floor of the roll's range like gear, together with the base. Five relics
priced live on 2026-12-28 had all read as 1 exalted; an Honour Resistance and
maximum Honour one asked at 5,595 meets nine others like it, half of them at
2,984 or more.

A Djinn Barya or an Inscribed Ultimatum is asked for at its area level or above.
A Prospero's Coin is searched by its base and mods among accessories, the only
category the site files it under.

### A craft base is floored at its item level

**sharp edge.** On a normal or magic item `ilvl` takes a min and
survives every rung of the ladder, because the level is the good itself.
Rares and uniques carry no item level filter at all, which is what lets
a genuinely comparable weapon a few levels lower be seen — a hand-built
search for one mace once surfaced an ilvl-75 listing sox could not.
Rune sockets and over-baseline quality are floored the same way and
survive every rung with it, so an item whose socket count or quality
nothing listed can match ends its ladder unpriced rather than priced
against bare copies.

### Advanced Item Descriptions must be on

**sharp edge.** Without inline ranges there is no roll quality and no
implicit floor, and nothing says which mod is a prefix, a suffix or
tier 1. Pricing degrades toward a stricter search rather than a wrong
one, but it degrades.

### The number is a ceiling, not a sale

**by design.** Every listing matched is better than ours on every
constrained axis, and being *listed* is not being *sold*. Nobody may
have paid the low. This is the whole basis of the method and the reason
the 25th percentile and median are shown beside it.

### The mod prices come from asks, in one league's first days

**rough.** They say what sellers ask, not what buyers paid, and they age:
a league's prices move fastest at the start. The estimate follows the
divine's exalted price and nothing else until the tables are refitted.
Some figures are not settled: life on crest shields and targes reads just
under 1x, and the sample allows anything from a third to one and a half.

### The search order is still hand-assigned

**unvalidated.** The weights that decide which mods the ladder keeps come
from reading build guides, and so do the coherence tags. Measured against
the fitted tables, some are off: mana on six slots, leech on gloves and
four weapons, and life on body armour are kept longer than they deserve.
Keeping the mods in the order of those tables did not price better: on 45
rares, each searched both ways within minutes, the median's miss was 0.95
times the old one, anywhere from 0.62 to 1.42, for 6% more searches.
Of the endgame item classes only waystones have been checked against live
prices.

### Prices are cached

**stale data.** A search result is replayed for 12 hours and the index
for 6, keyed on the exact query. A cached search says so in its row, but
it can be half a day behind a moving market. Rate limits are the reason: `5:10:60`
searches per window, and the longer clauses bite harder — `30:300` is six
searches a minute sustained, one item at six rungs. The exchange fills
run the other way: a session starts on whatever snapshot the cache last
held, swaps in a fresh one as soon as it arrives, and fetches again every
hour for as long as it runs (see above). poe2scout
itself can fall behind — its hourly snapshots stopped for a day on
2026-08-27 — which is what the snapshot-age warning reads.

---

Generated from the implementation: `src/sox/pricing.py` picks the source, and in
`src/sox/valuation/` `candidates.py` says which uniques escalate,
`worth.py` prices the mods, `query.py` builds the search (`equipment.py` floors
the item's totals, `ladder.py` orders what widening drops, `waystones.py` scores
a stone), and `trade_pricer.py` widens and averages. Where this page and the code
disagree, the code is right and this page is stale.
