"""Human-readable price output.

An item we could not price is shown as unpriced, never as zero: a quiet
omission reads as "worth nothing", which is exactly the wrong impression.
"""

from __future__ import annotations

from dataclasses import dataclass

from sox.price_rows import list_at_lines, price_lines, worth_lines
from sox.price_text import BLUE, DIM, RESET, UNSEARCHED, fmt_price
from sox.valuation.classify import (
    ItemClass,
    Rarity,
    classify,
    display_name,
    rarity_of,
)
from sox.valuation.danger import dangers
from sox.valuation.mods import COHERENCE_FROM
from sox.valuation.properties import quality_percent, socket_count
from sox.valuation.unidentified import describe, is_unidentified
from sox.valuation.waystones import run_or_sell, sale_searches, waystone_stat_texts
from sox.valuation.worth import Worth

# A waystone's deadly mods wear the same red as the mods a price does not
# account for; the risky tier stays off the report.
#
# Its loot score wears its band as a colour: grey reroll, blue run
# it, yellow juice it, orange chase — bold from yellow up, so the good ones
# stand out at a glance. The word would be the colour said twice.
LOOT_COLOURS = {
    "reroll": "\033[90m",
    "run it": "\033[94m",
    "juice it": "\033[1;33m",
    "chase": "\033[1;38;2;255;140;0m",
}

# The game's own rarity hues, as the tooltip paints an item's header —
# yellow rare, blue magic, orange unique, white normal — and the name and
# base share the one colour there, so they do here. 24-bit, because the
# nearest of the terminal's sixteen is a different yellow; a terminal
# without it rounds to its own palette. Brighter than the tooltip's own
# values: those sit on a near-black panel, and its unique orange
# (175, 96, 37) read as brown on a terminal.
RARITY_RGB = {
    Rarity.NORMAL: (255, 255, 255),
    Rarity.MAGIC: (160, 160, 255),
    Rarity.RARE: (255, 255, 119),
    Rarity.UNIQUE: (255, 140, 0),
}
# A gem or a currency has no rarity; the game paints those by what they are.
CLASS_RGB = {
    ItemClass.GEM: (64, 224, 208),
    ItemClass.CURRENCY: (222, 205, 160),
}


def title_colour(item: dict) -> str:
    rgb = RARITY_RGB.get(rarity_of(item)) or CLASS_RGB.get(classify(item))
    return "\033[38;2;%d;%d;%dm" % rgb if rgb else ""


def title(item: dict) -> str:
    """The item's name and base, in the colour the game gives its rarity."""
    text = display_name(item) + (
        f"  [{item.get('baseType')}]" if item.get("name") else "")
    colour = title_colour(item)
    return f"{colour}{text}{RESET}" if colour else text


@dataclass(frozen=True)
class PricedItem:
    name: str
    item_class: ItemClass
    price_ex: float | None
    source: str            # index | exchange | trade | unpriced
    tag: str | None
    reason: str = ""
    listings: int = 0              # how many we priced
    matches: int = 0               # how many the search found
    rune_inflated: int = 0         # dropped: only met the floor via runes
    from_cache: bool = False
    median_ex: float | None = None
    p25_ex: float | None = None
    confidence: str = "firm"
    skewed: bool = False
    relax_used: int = 0
    rungs: tuple[tuple[int, int, tuple[float, ...]], ...] = ()   # (stats, matches, prices) above the price
    score: int = 0
    breakdown: tuple[tuple[str, object], ...] = ()
    coherence_group: str | None = None
    coherence_count: int = 0
    coherence_bonus: int = 0
    searches_used: int = 0
    quantity: int = 0
    offers: int = 0        # exchange: sellers in the book
    stock: int = 0         # exchange: units they hold
    ask_ex: float | None = None   # exchange: what one costs to buy
    bid_ex: float | None = None   # exchange: what someone will pay
    quoted: str = ""            # exchange: the currency the book was read in
    traded_ex: float = 0.0        # exchange fills: exalted actually exchanged
    searched_group: str | None = None
    searched_stats: tuple[str, ...] = ()
    query_stats: tuple[str, ...] = ()      # each filter sent, with its floor
    unsearched: tuple[tuple[str, str], ...] = ()   # (mod text, why not)
    map_stats: tuple[str, ...] = ()        # waystone minimums the search sent
    loot: tuple[float, str] | None = None  # waystone loot score and verdict
    sale: tuple[str, ...] = ()             # waystone: the totals that sell it
    search_down: float = 0.0               # seconds of search lockout, if any
    exchange_down: float = 0.0             # seconds of exchange lockout, if any
    exchange_closed: str = ""              # why its book cannot be read at all
    item_class_name: str = ""            # the game's own label, e.g. "Quarterstaves"
    category: str | None = None            # the trade category searched
    roll_pct: float | None = None
    best_roll_pct: float | None = None
    worth: Worth | None = None            # a rare's mods, priced one by one

    @property
    def counted_ex(self) -> float | None:
        """What the session total counts: the mods' worth where there is one.
        It misses the real ask by 3.5 times, the cheapest comparable by 8."""
        return self.price_ex if self.worth is None else self.worth.price_ex


def _searched_lines(priced: PricedItem) -> list[str]:
    """What the search asked for."""
    lines: list[str] = []
    # A waystone's stats are properties, not mods, so they appear nowhere in the
    # breakdown and this row is their only mention.
    totals = "  ·  ".join(priced.map_stats)
    if priced.searched_stats and priced.searched_group:
        # The mods themselves are highlighted in the score breakdown, so
        # listing them again here would say the same thing twice. The query
        # lines are different information: the floors it asked at, and the
        # pseudo sums, which appear nowhere else.
        lines.append(f"  searched   as {priced.searched_group}")
        for line in priced.query_stats:
            lines.append(f"             {BLUE}{line}{RESET}")
        if totals:
            lines.append(f"             {totals}")
    elif priced.query_stats:
        # No dominant buyer, no "as" — but the query still went out and its
        # floors still need stating.
        head, *rest = priced.query_stats
        lines.append(f"  searched   {BLUE}{head}{RESET}" + (f"  ·  {totals}" if totals else ""))
        lines += [f"             {BLUE}{line}{RESET}" for line in rest]
    elif totals:
        lines.append(f"  searched   {totals}")
    return lines


def _loot_lines(item: dict, priced: PricedItem, rates: dict[str, float]) -> list[str]:
    """A waystone's score, what it sells for, and the mods that kill."""
    # The tooltip shows the totals and no opinion; this is the opinion.
    score, verdict = priced.loot
    line = f"  loot       {LOOT_COLOURS.get(verdict, '')}{score}{RESET}"
    # What it sells for, and whether that beats running it. Only on a price
    # its own search found: the tier's book is not this stone's price, and
    # a low far under the rest is one seller's, so the 25th answers there.
    asks = priced.p25_ex if priced.skewed else priced.price_ex
    advice = run_or_sell(item, asks, rates.get("divine"))
    if advice and priced.source == "trade" and priced.tag != "waystone-floor":
        # Priced on fewer totals than it has: nothing as good is listed.
        every = waystone_stat_texts(item, "map.waystone", sale_searches(item)[0])
        more = "" if set(every) <= set(priced.map_stats) else " or more"
        line += f"  ·  {fmt_price(asks, rates)}{more}, {advice}"
    # The score says it is poor; the market buys it anyway, and on what.
    if priced.sale:
        line += "  ·  sell — " + ", ".join(priced.sale)
    lines = [line]
    # The mods that kill the player, red and one per row: the score
    # says nothing about whether the map can be run, and nothing else
    # on a stone's report shows its mods. Only the deadly tier — the
    # risky one is most of every stone, and a line that is always
    # there says nothing.
    flagged = dangers(item)
    rows = [f"{UNSEARCHED}{text}{RESET}" for text, tier in flagged if tier == "deadly"]
    risky = sum(1 for _, tier in flagged if tier == "risky")
    if risky:
        rows.append(f"{DIM}{risky} risky{RESET}")
    if rows:
        lines.append(f"  danger     {rows[0]}")
        lines += [f"             {row}" for row in rows[1:]]
    return lines


def render(item: dict, priced: PricedItem, rates: dict[str, float]) -> str:
    # The rarity in words as well as in the title's colour: colour does not
    # grep, and a junk rare is never searched, so the search pin that names
    # the rarity never printed and nothing said the talisman was rare.
    rarity = rarity_of(item)
    # Beside the item level, because they are the same kind of fact: what
    # the physical object is before a mod is read — and on a craft base
    # they are most of the price.
    quality = quality_percent(item)
    sockets = socket_count(item)
    lines = [
        title(item),
        "  type       "
        + (f"{rarity.value} · " if rarity else "")
        # The row shows where the corrupted flag came from — the small red
        # word at the tooltip's foot.
        + ("corrupted · " if item.get("corrupted") else "")
        + (f"{describe(item)} · " if is_unidentified(item) else "")
        + f"{priced.item_class_name or priced.item_class}"
        + (f" → {priced.category}" if priced.category else "")
        + (f"   ilvl {item['ilvl']}" if item.get("ilvl") else "")
        + (f"   quality +{quality}%" if quality else "")
        + (f"   sockets {sockets}" if sockets else ""),
    ]

    lines += _searched_lines(priced)
    if priced.loot:
        lines += _loot_lines(item, priced, rates)
    if priced.unsearched:
        # The query lines above say what the price rests on; this is the
        # rest of the item — dropped by widening, or never searchable — so
        # the reader knows what the number does NOT account for.
        width = max(len(text) for text, _ in priced.unsearched)
        rows = [f"{UNSEARCHED}{text:<{width}}  ({why}){RESET}"
                for text, why in priced.unsearched]
        lines.append(f"  unsearched {rows[0]}")
        lines += [f"             {row}" for row in rows[1:]]
    # Not for a waystone: its mods are difficulty, and a cluster of them
    # serves no buyer. Only from the size that asks more: two or three mods
    # for one buyer ask what the same mods ask apart.
    if priced.coherence_group and priced.coherence_count >= COHERENCE_FROM \
            and not priced.loot:
        lines.append(f"  coherence  {priced.coherence_count} mods cluster on "
                     f"{priced.coherence_group}")
    if priced.worth is not None:
        lines += worth_lines(priced.worth, rates) + list_at_lines(priced, rates)
    elif rarity is Rarity.RARE and not item.get("identified", True) and not priced.loot:
        lines.append("  mods       not known yet — the item is unidentified")

    # Last: the rows above explain how the number was arrived at, and the
    # number is what you read off the end.
    lines += price_lines(item, priced, rates)
    if priced.search_down and priced.price_ex is not None:
        lines.append(f"             search down, {priced.search_down / 60:.0f} min "
                     "left — priced without it")
    elif priced.search_down and priced.tag == "unpriced:above-market":
        # A stone is asked about twice; the lockout fell between the two.
        lines.append(f"             search down, {priced.search_down / 60:.0f} min "
                     "left — only part of it was asked")
    # The book was refused, not empty: without this an index price under an
    # exchange lockout reads as the exchange having nothing to say.
    if priced.exchange_down or priced.exchange_closed:
        lines.append("             exchange " + (
            f"closed: {priced.exchange_closed}" if priced.exchange_closed
            else f"down, {priced.exchange_down / 60:.0f} min left") + " — " + (
            "priced without it" if priced.price_ex is not None
            else "its book was not read"))
    return "\n".join(lines)