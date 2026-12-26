# Waystones

What a waystone is worth, and what makes one worth more. Measured
2026-12-26 on 1.0, in Conquerors of Wraeclast, through SoX's own trade
client, the way the rest of [the pricing algorithm](pricing-algorithm.md)
was. A divine was 363 exalted that day and a chaos orb 14.6.

## What loot is

Every waystone modifier is one bad thing for you and one fixed loot line,
and the tooltip sums the loot lines into five totals. Buyers filter on the
five, so SoX searches a stone on them (`waystone_filters`) and scores it on
four (`LOOT_WEIGHTS`):

| Total | What it does (0.5.0 notes) | Weight |
|---|---|---|
| Monster Rarity | more magic and rare monsters, and more modifiers on the rare ones | 1.0 |
| Pack Size | bigger packs, and a chance of one more rare in a rare pack | 1.0 |
| Monster Effectiveness | 1% more items for every 2% | 0.5 |
| Item Rarity | better drops, less so the more your character already has | 0.5 |
| Waystone Drop Chance | more waystones, no other loot; searched, not scored | none |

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
loot score **113** (90 and up is a chase stone). Thirty fifteens with
Monster Rarity 100 or more were listed, from 7 to 8 divines.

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
pinned, uncorrupted unless said. In exalted, of the cheapest ten.

| Search | Matches | Low · 25th · median |
|---|---|---|
| T14, anything | 4,962 | 1 · 1 · 1 |
| T15, anything, 2 ex or less | 9,286 | 1 · 1 · 1 |
| T15 monster rarity 60+ | 2,984 | 15 · 15 · 15 |
| T15 monster rarity 70+ | 588 | 410 · 483 · 497 |
| T15 monster rarity 80+ | 397 | 570 · 585 · 585 |
| T15 monster rarity 100+ | 30 | 2,486 · 2,907 · 2,907 |
| T15 pack size 35+ | 1,086 | 15 · 29 · 29 |
| T15 item rarity 50+ | 3,328 | 1 · 2 · 2 |
| T15 item rarity 80+ | 36 | 278 · 307 · 322 |
| T15 effectiveness 30+ | 8,361 | 1 · 2 · 2 |
| T15 effectiveness 40+ | 5,452 | 15 · 15 · 15 |
| T15 effectiveness 50+ | 1,477 | 278 · 278 · 278 |
| T15 drop chance 120+ | 284 | 15 · 17 · 44 |
| T15 monster rarity 60+ and pack size 20+ | 48 | 44 · 73 · 80 |
| T15 monster rarity 80+, pack size 20+, item rarity 50+ | 0 | |
| T16, anything, 60 ex or less | 9,832 | 29 · 29 · 29 |
| T16 pack size 25+ | 9,981 | 44 · 44 · 44 |
| T16 monster rarity 60+ | 3,180 | 88 · 88 · 101 |
| T16 monster rarity 80+ and pack size 20+ | 0 | |

**A search with 10,000 matches has no low.** The site cuts the list at
10,000 before it sorts it, so the cheapest ten are the cheapest of a sample.
Every Tier 16 read "from 73 ex" that way while 7,700 of them asked 40 or
less. A price ceiling brings the count under the cap and the real low back.

**A fifteen is a commodity.** Thousands ask 1 ex one at a time. The bulk book
holds 2,900 more, and SoX reads that at 10 ex, because its cheaper offers are a
few stones each. A stone is worth no more than that until one of its totals
nears the top of its range.

**Price is a cliff on one total, not a sum of five.** Monster rarity 60 is a
chaos orb and 70 is more than a divine. Item rarity 50 is 2 ex and 80 is most
of a divine. Effectiveness does the same between 40 and 50. Pack size is the
exception: 35 asks about two chaos orbs.

**Monster rarity is now the one that pays.** In August every total topped out
at about a divine. Monster rarity 100 has since gone to eight. Item rarity and
effectiveness stayed where they were, and pack size and drop chance fell.

**Two good totals beat one, when they exist.** Monster rarity 60 with pack
size 20 asks 44 to 80, against 15 for the rarity alone, on 48 listings. Ask
for a third and nothing is listed, on a fifteen or a sixteen.

**A sixteen is 29 ex on its own,** down from 100 in August. Monster rarity 60
lifts it to 88 to 101.

**The sixteen's bulk book is thin.** It held 22 stones, from 30 ex. In August
its cheapest offer was one idle account with 63 stones at 1 ex, under real
asks from 70, so SoX does not price a sixteen off it.

## What SoX does with this

- **The search is for selling.** A stone scoring 70 or more (`RUN_LOOT`) is
  one to run, so it is priced off its tier's book and not searched. Under 70,
  it is searched when a single total is at its cliff: monster rarity 60, pack
  size 35, item rarity 80, effectiveness 50, drop chance 120 (`SALE_CLIFFS`).
  All five still marked the jump in December. The search asks for those
  totals alone, and the loot row names the one that sells the stone.
- **The score is about loot and the price is about scarcity.** They disagree
  on pack size, and both are shown.
- **A sixteen is searched whatever it scores.** When nothing at least as good
  is listed, its floor is the cheapest of its tier, asked again under each
  low until the answer fits under 10,000.

The cliffs belong to one league. Run the script again after a patch or a
new league and move them.
