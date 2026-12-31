# Waystones

What a waystone is worth, and what makes one worth more. Measured
2026-12-26 on 1.0, in Conquerors of Wraeclast, through SoX's own trade
client, the way the rest of [the pricing algorithm](pricing-algorithm.md)
was. A divine was 364 exalted that day and a chaos orb 14.6.

## What loot is

Every waystone modifier is one bad thing for you and one fixed loot line,
and the tooltip sums the loot lines into five totals. Buyers filter on the
five, so SoX searches a stone on them (`waystone_filters`) and scores it on
four (`LOOT_WEIGHTS`):

| Total | What it does (0.5.0 notes) | Weight |
|---|---|---|
| Monster Rarity | more magic and rare monsters, and more modifiers on the rare ones | 0.9 |
| Pack Size | bigger packs, and a chance of one more rare in a rare pack | 0.9 |
| Monster Effectiveness | 1% more items for every 2% | 0.6 |
| Item Rarity | better drops, multiplied with your character's own rarity | 0.7 |
| Waystone Drop Chance | more waystones, no other loot; not scored | none |

The weights are the expected loot of a stone, worked out from the 1.0 game
data. A magic monster drops 5 times the items of a normal one and a rare 21
times, each with better rarity, and each total changes how many of them
there are or what they drop. The data leaves some things open: how many
monsters a map holds, how fast value grows with rarity, and how much loot no
monster drops. Those were drawn 4,000 times over wide ranges. The score puts
random fifteens in the order of their expected loot at 0.96 out of 1 (0.84 to
0.99 over the draws). The weights before it, 1, 1, 0.5 and 0.5, managed 0.90.
Nobody has published drops per map for 1.0 beside the stone's totals, so this
rests on the game's rules and not on counted drops.

A stone at 70 drops around 1.5 times what a stone without totals does, and
the best one around 1.6 times.

Each modifier adds a fixed amount to one of the first four, and 10 to 25 to
the drop chance. These are worked out from the modifiers and totals of 230
listed stones, and they give every total on every stone exactly:

| Adds to | Side | Modifiers |
|---|---|---|
| Monster Rarity | prefix | monster damage 25, monster life 23, armour break 19 |
| | suffix | armoured 18, less extra damage from crits 18 |
| Pack Size | prefix | crits 9, monster speed 9, extra lightning 8, accuracy 7, poison 7 |
| | suffix | maximum resistances 10, Temporal Chains 8, shocked ground 7, flask charges 7, evasive 6 |
| Item Rarity | prefix | penetration 16, extra chaos 15, extra cold 14 |
| | suffix | less recovery 15, monster resistances 14, Elemental Weakness 13, energy shield 13, |
| | | cooldowns 12, chilled ground 12, inflicting ailments 11, curse effect 10 |
| Effectiveness | prefix | extra fire 16, stun 13, bleeding 13 |
| | suffix | Enfeeble 16, ignited ground 15, ailment and stun thresholds 13 |

Three modifiers of the 0.5 list were on none of the 230: an extra modifier
on rare monsters, extra projectiles, and larger areas of effect.

With three prefixes and three suffixes, that puts these tops on an
uncorrupted stone: Monster Rarity 103, Pack Size 51, Item Rarity 87,
Effectiveness 86, Drop Chance 130.

## The best natural stone

Monster damage, monster life and armour break in front, armoured, less crit
damage and maximum resistances behind: Monster Rarity 103, Pack Size 10,
loot score **102** (90 and up is a chase stone). Fourteen fifteens with
Monster Rarity 90 or more were listed that evening, all from 10 divines.

It also hits hard, has more life, breaks your armour and lowers your
resistance caps. The danger line says so.

## Making one

1. **Tier 15.** Sixteen comes only from corrupting. Alchemy to four
   modifiers, two Exalts to six.
2. **Reroll** with Chaos Orbs, which swap one modifier at a time. The four
   Chaotic omens that rerolled a whole stone toward one total can no longer
   be obtained in 1.0, so that shortcut from the 0.5 guides is gone.
3. **Vaal**, optional. In 0.5 it had four outcomes, a quarter each: a tier
   up or down with new modifiers, which is the only way to 16; one side kept
   and the other rerolled; modifiers added past six; nothing.

Two more things older guides describe are gone. Instilling a waystone was
removed in 0.4.0, and the Preserved Vertebrae behind the Abyssal modifiers
has not traded this league.

## What the market pays

`scripts/waystone_floors.py`: instant-buyout listings, rare, the tier
pinned, uncorrupted unless said. In exalted, of the cheapest ten to twenty.

| Search | Matches | Low · 25th · median |
|---|---|---|
| T14, anything | 4,962 | 1 · 1 · 1 |
| T15, anything, 2 ex or less | 9,286 | 1 · 1 · 1 |
| T15 monster rarity 60+ | 2,755 | 3 · 5 · 15 |
| T15 monster rarity 70+ | 457 | 496 · 570 · 584 |
| T15 monster rarity 80+ | 249 | 716 · 728 · 728 |
| T15 monster rarity 100+ | 14 | 3,623 · 3,641 · 3,641 |
| T15 pack size 35+ | 972 | 15 · 29 · 29 |
| T15 pack size 40+ | 316 | 73 · 73 · 73 |
| T15 item rarity 50+ | 3,693 | 1 · 2 · 2 |
| T15 item rarity 60+ | 674 | 28 · 29 · 29 |
| T15 item rarity 70+ | 163 | 85 · 102 · 131 |
| T15 item rarity 80+ | 36 | 278 · 278 · 321 |
| T15 effectiveness 30+ | 7,849 | 1 · 1 · 3 |
| T15 effectiveness 40+ | 4,974 | 5 · 15 · 15 |
| T15 effectiveness 45+ | 2,342 | 73 · 73 · 88 |
| T15 effectiveness 50+ | 1,523 | 245 · 251 · 292 |
| T15 drop chance 120+ | 284 | 15 · 17 · 44 |
| T15 monster rarity 60+ and pack size 20+ | 48 | 44 · 73 · 80 |
| T15 monster rarity 80+, pack size 20+, item rarity 50+ | 0 | |
| T16, anything, 60 ex or less | 9,832 | 29 · 29 · 29 |
| T16 pack size 25+ | 9,981 | 44 · 44 · 44 |
| T16 monster rarity 60+ | 3,180 | 88 · 88 · 101 |
| T16 monster rarity 80+ and pack size 20+ | 0 | |

**A search at the site's cap has no low.** The site cuts the list at 100,000
(10,000 when this was measured) before it sorts it, so the cheapest ten are
the cheapest of a sample.
Every Tier 16 read "from 73 ex" that way while 7,700 of them asked 40 or
less. A price ceiling brings the count under the cap and the real low back.

**A fifteen is a commodity.** Thousands ask 1 ex one at a time. The bulk book
holds 2,900 more, and SoX reads that at 10 ex, because its cheaper offers are a
few stones each. A stone is worth no more than that until one of its totals,
or two together, nears the top of its range.

**Price jumps near the top of a total's range.** Monster rarity 60 asks up to
a chaos orb and 70 more than a divine. Item rarity 50 is 2 ex and 80 is most
of a divine. Effectiveness does the same between 40 and 50. Pack size is the
exception: 35 asks about two chaos orbs.

**Monster rarity is now the one that pays.** In August every total topped out
at about a divine. Monster rarity 100 has since gone to ten. Item rarity and
effectiveness stayed where they were, and pack size and drop chance fell.

**Two totals together sell before either does alone.** Monster rarity 43
asks 1 ex and so does effectiveness 31, and a stone with both asks 146.
Monster rarity 55 with pack size 26 asks 146 as well.

**A sixteen is 29 ex on its own,** down from 100 in August. Monster rarity 60
lifts it to 88 to 101.

**The sixteen's bulk book is thin.** It held 22 stones, from 30 ex. In August
its cheapest offer was one idle account with 63 stones at 1 ex, under real
asks from 70, so SoX does not price a sixteen off it.

## Run it or sell it

What a stone asks says almost nothing about what it drops. Loot is against a
stone without totals, for uncorrupted fifteens:

| Stone | Asks | Loot |
|---|---|---|
| the best at 2 ex or less | 1 to 2 ex | 1.55 times |
| the best at a chaos orb or less | 15 ex | 1.59 times |
| monster rarity 70 to 79 | 584 ex | 1.57 times |
| monster rarity 80 to 89 | 728 ex | 1.60 times |
| monster rarity 90 and up | 3,641 ex | 1.63 times |
| item rarity 80 and up | 292 ex | 1.37 times |
| effectiveness 50 to 69 | 292 ex | 1.35 times |
| pack size 40 and up | 73 ex | 1.28 times |

So a dear stone is worth more sold. Take the case that favours it most, where
all the value comes from rare monsters: a stone with monster rarity 80 still
pays for itself only if a plain map earns more than 10 divines. Published 1.0
farms of 20 to 67 maps report 2 to 4.5 divines of profit a map.

SoX draws the line at a quarter of a divine (`RUN_UNDER_DIV`). That is about
what the best stone's extra loot is worth over a stone for a chaos orb.

These are asking prices, but dear stones do leave at them. On 2026-12-26 the
cheapest listings of each kind were looked up again three and a half hours
later:

| Stone | Asked | Gone at that price |
|---|---|---|
| effectiveness 60 | 570 to 584 ex | 19 of 20 |
| monster rarity 70 | 496 to 584 ex | 4 of 20 |
| monster rarity 80 | 716 to 728 ex | 7 of 20 |
| monster rarity 100 | 10 to 12 divines | 3 of 14 |
| item rarity 80 | 278 to 409 ex | 1 of 20 |
| monster rarity 60, for comparison | 3 to 15 ex | 15 of 20 |

Gone means sold or taken down, so these are upper bounds. Item rarity is the
slow one: expect to wait for a buyer.

## What SoX does with this

```mermaid
%%{init: {"htmlLabels": false, "flowchart": {"htmlLabels": false},
  "themeCSS": ".edgeLabel rect {opacity: 1}"}}%%
flowchart TD
    S[Waystone] --> Q{Loot 70+?}
    Q -->|yes| A[Search all<br/>its totals]
    Q -->|no| C{Total at<br/>its cliff?}
    C -->|yes| A
    C -->|no| B[Tier's<br/>bulk book]
    A -->|none listed| F[Search the<br/>top totals]
    A -->|loot 70+| P{Over 1/4<br/>divine?}
    A -->|under 70| X[Sell it]
    F --> P
    P -->|yes| X
    P -->|no| R[Run it]
```

- **A stone scoring 70 or more (`RUN_LOOT`) is searched for its sale price**,
  and the price stands beside the score with `run it` or `sell it`.
- **Under 70, a stone is searched when one total is at its cliff**
  (`SALE_CLIFFS`): monster rarity 60, pack size 35, item rarity 60,
  effectiveness 45, drop chance 120. From there the total alone asks about a
  chaos orb or more. The loot row names it.
- **The search asks for every loot total the stone has**, at its own numbers.
  On 20 listed stones scoring 70 or more, the cheapest answer was typically
  1.1 times off the stone's own ask. Asking only for the totals at their
  cliff was 15 times off.
- **When nothing as good is listed**, it asks again for fewer: the totals at
  their cliff, or the two that score most. The answer then reads `or more`.
- **Any other stone is priced off its tier's bulk book** and not searched.
- **A sixteen is searched whatever it scores.** When nothing at least as good
  is listed, its floor is the cheapest of its tier, asked again under each
  low until the answer fits under the site's cap.

The cliffs and the prices belong to one league. Run the script again after a
patch or a new league and move them.
