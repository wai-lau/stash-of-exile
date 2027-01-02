"""The report's rows about money: the price, and what to ask for the item.

They come last on the screen: the rows above explain how the number was
arrived at, and the number is what you read off the end.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sox.price_text import (
    DIM,
    RESET,
    UNSEARCHED,
    fmt_price,
    fmt_row,
    price_colour,
    roughly,
)
from sox.valuation.candidates import score_needed
from sox.valuation.trade_pricer import SEARCH_CAP
from sox.valuation.unidentified import RUNG_NAMES, is_unidentified
from sox.valuation.worth import ask_for, week_range

if TYPE_CHECKING:
    from sox.report import PricedItem

# Why nothing priced it, for the tags that have no line of their own.
UNPRICED = {
    "unpriced:no-book": "nobody trades this tier in bulk",
    "unpriced:unknown-class": "sox does not know this kind of item",
    "unpriced:no-index": "the price index does not list it",
}
INDENT = " " * 13
# What fits beside the indent on a terminal of about 97 columns.
NOTES_WIDTH = 84


def _why_unpriced(priced: PricedItem) -> str:
    tag = priced.tag or ""
    if tag == "unpriced:book-closed":
        return f"the bulk exchange {priced.exchange_closed}"
    kind, _, name = tag.rpartition(":")
    if kind == "unpriced:no-category":
        return f"sox does not know where the trade site files {name!r}"
    return UNPRICED.get(tag, tag or "unknown")


def _notes(parts: list[str]) -> list[str]:
    """The small print under a price: as few lines as the notes fit on, and
    never one cut in two."""
    lines: list[str] = []
    for text in filter(None, parts):
        if lines and len(lines[-1]) + len(text) + 3 <= NOTES_WIDTH:
            lines[-1] += f" · {text}"
        else:
            lines.append(text)
    return [INDENT + line for line in lines]


def _unit_once(prices: list[str]) -> str:
    """"5, 8, 343 ex": fmt_row quotes them all in one unit."""
    unit = prices[-1].rpartition(" ")[2]
    return ", ".join(price.removesuffix(f" {unit}") for price in prices) + f" {unit}"


def price_lines(item: dict, priced: PricedItem, rates: dict[str, float]) -> list[str]:
    """The market, exchange or index block, or why there is no price."""
    if priced.price_ex is None:
        return _unpriced_lines(item, priced)
    if priced.source == "trade":
        return _market_lines(item, priced, rates)
    if priced.source == "exchange":
        return _exchange_lines(priced, rates)
    return _index_lines(priced, rates)


def _unpriced_lines(item: dict, priced: PricedItem) -> list[str]:
    out: list[str] = []
    if priced.tag == "junk":
        # The generic advice about --force lives in the watch banner; on
        # every junk item it is noise. What is worth showing is what this
        # particular item scored, and why.
        # The score block below prints the same rows, so the verdict
        # only needs the number it failed against.
        out.append(f"  verdict    JUNK  (score {priced.score}, needs {score_needed(item)})")
    elif priced.tag == "unpriced:above-market":
        out.append("  price      nothing as good is listed: "
                   + ("go by the ask above" if priced.worth is not None else
                      "price it by hand, it may be the good one"))
    elif priced.tag == "mods-only":
        out.append("  price      not searched: go by the ask above")
    elif priced.tag == "unpriced:unidentified":
        out.append("  price      not searched: identify it first")
    elif priced.tag == "unpriced:not-traded-unidentified":
        out.append("  price      not traded unidentified: identify it first")
    elif priced.tag == "unpriced:search-down":
        out.append(f"  price      not priced: search down, "
                   f"{priced.search_down / 60:.0f} min left"
                   + (", go by the ask above" if priced.worth is not None else ""))
    else:
        out.append(f"  price      not priced: {_why_unpriced(priced)}")
    return out


def _market_lines(item: dict, priced: PricedItem, rates: dict[str, float]) -> list[str]:
    out: list[str] = []
    # Put a weak sample FIRST and in capitals. Buried under the numbers it
    # reads as a footnote, and the number gets believed anyway.
    few = f"{priced.listings} similar listing{'s' if priced.listings != 1 else ''}"
    if priced.confidence == "very-thin":
        out.append(f"  !! GUESS   only {few}: NOT a price")
    elif priced.confidence == "thin":
        out.append(f"  !! THIN    only {few}: a rough bound")
    low, p25, median = fmt_row(
        [priced.price_ex, priced.p25_ex, priced.median_ex], rates)
    # Only the amounts are lit. "low", "25th" and "median" are labels, and
    # a row lit end to end makes them compete with the numbers they name —
    # the answer is three prices, and the words are how to read them.
    #
    # fmt_row quotes the whole row in one unit, chosen from the low, so
    # the low is what says which unit this price is in.
    colour = price_colour(low)
    # A low more than ten times under the median is one seller dumping.
    # The row still leads with it, but marked, so the row itself says which
    # of its three prices to read rather than leaving that to a line
    # above it.
    market = (f"low {DIM}{low} (dump){RESET}" if priced.skewed
              else f"low {colour}{low}{RESET}")
    if priced.p25_ex is not None:
        market += f"  ·  25th {colour}{p25}{RESET}"
    if priced.median_ex is not None:
        market += f"  ·  median {colour}{median}{RESET}"
    out.append(f"  market     {market}")
    return out + _notes(_market_notes(priced)) + _tighter_lines(item, priced, rates)


def _market_notes(priced: PricedItem) -> list[str]:
    """How to read the market row, what changes the reading first."""
    capped = priced.matches >= SEARCH_CAP
    notes = []
    # Live, a ring whose comparables ran 1 / 20 / 45 ex was reported as a 1 ex
    # item, and four items priced that way totalled 4 ex for the session.
    if priced.skewed and priced.price_ex and priced.median_ex:
        times = priced.median_ex / priced.price_ex
        notes.append(f"low is {times:,.0f}x under the median: go by the 25th")
    # `listings` is only ever the cheapest handful, since one fetch finds the
    # low end. The match count says whether the price is supported.
    if priced.matches and priced.matches > priced.listings:
        notes.append(f"cheapest {priced.listings} of {priced.matches:,}{'+' * capped}")
    elif priced.confidence not in ("thin", "very-thin"):    # said above the price
        notes.append(f"{priced.listings} listed")
    # Past the cap the trade engine truncates BEFORE sorting. Measured live:
    # tier 15+ alone floored at 3 ex while the strictly narrower tier 15+,
    # rarity 24+ floored at 1, impossible unless each "cheapest" is the
    # cheapest of a different sample. It is.
    if capped:
        notes.append("only a sample, the true low may be lower")
    if priced.tag == "waystone-floor":
        notes.append("none as good is listed: its tier's cheapest, yours is worth more")
    if priced.relax_used:
        times = "once" if priced.relax_used == 1 else f"{priced.relax_used} times"
        notes.append(f"widened {times}, so a floor")
    if priced.rune_inflated:
        notes.append(f"{priced.rune_inflated} rune-only skipped")
    # A replayed price cost no request and can be hours old.
    if priced.from_cache:
        notes.append("cached")
    return notes


def _tighter_lines(item: dict, priced: PricedItem, rates: dict[str, float]) -> list[str]:
    """The rungs above the price, each too thin to price on and each an
    answer the firm rung cannot give: what the buyer of THIS item sees.
    One belt at 35 divine is a result; so is nothing at all."""
    out: list[str] = []
    width = 17 if is_unidentified(item) else 14
    for i, (asked, matches, prices) in enumerate(priced.rungs):
        label = f"{asked} stat" + ("" if asked == 1 else "s")
        if i == 0 and asked > 1:
            label = f"all {label}"
        if is_unidentified(item):
            label = RUNG_NAMES[i]
        found = f"{matches:,} listed" if matches else "none listed"
        if prices:
            found += f": {_unit_once(fmt_row(list(prices), rates))}"
        out.append(("  tighter    " if i == 0 else "             ")
                   + f"{label:<{width}}{found}")
    return out


def _exchange_lines(priced: PricedItem, rates: dict[str, float]) -> list[str]:
    out: list[str] = []
    # The deep book. Depth is the evidence here, not listing count: the
    # junk end of every book is thin, and stock is what steps over it.
    #
    # Dressed like the market row: the amount is lit, and a divine price
    # wears the colour inside out. The unit alone also says which book the
    # number came off — an item dear enough trades against divine and
    # hardly at all against exalted, and a price reading "div" IS that
    # fact, so it is not repeated in words below.
    price = fmt_price(priced.price_ex, rates)
    colour = price_colour(price)
    out.append(f"  exchange   {colour}{price}{RESET}"
                 + (f"   ({priced.offers:,} offers, {priced.stock:,} in stock)"
                    if priced.offers else ""))
    # The spread is the honest width of the answer. A price quoted without
    # it reads as one number when the market is two.
    if priced.bid_ex is not None and priced.ask_ex is not None:
        bid, ask = fmt_row([priced.bid_ex, priced.ask_ex], rates)
        colour = price_colour(bid)
        out.append(f"             bid {colour}{bid}{RESET}"
                   f"  ·  ask {colour}{ask}{RESET}")
    elif priced.ask_ex is not None and priced.offers:
        out.append(f"{INDENT}ask only, no bids")
    notes = []
    # A fills price rests on completed trades, not listings — the one
    # measurement bait cannot touch — and the row says which it is.
    if priced.quoted == "fills":
        notes.append(f"traded in game: {priced.traded_ex:,.0f} ex in the last snapshot")
    # What is listed is all worse than this stone on some total, so the book
    # by tier is a floor, not a price.
    if priced.tag == "waystone-floor":
        notes.append("none as good is listed: its tier's bulk price, yours is worth more")
    # Rerouted here from a search that hit the cap, where the sort reads only a
    # kept sample. Unsaid, the item looks like it was never searchable at all.
    if priced.tag == "capped-search":
        notes.append("bulk price: 100,000+ are listed, too many to search")
    return out + _notes(notes)


def _index_lines(priced: PricedItem, rates: dict[str, float]) -> list[str]:
    out: list[str] = []
    # Dressed like the market and exchange rows: the source is not the
    # price. Plain, a 1.31 div index price sat beside a lit 1 div
    # exchange price and only one of them was worth spotting.
    price = fmt_price(priced.price_ex, rates)
    colour = price_colour(price)
    out.append(f"  index      {colour}{price}{RESET}"
                 + (f"   ({priced.quantity:,} listed)" if priced.quantity else ""))
    if priced.quantity and priced.quantity < 20:
        out.append(f"{INDENT}few listed, so a weak price")
    if priced.roll_pct is not None:
        # The mean alone reads as a verdict on the item, but escalation
        # turns on the BEST roll — a copy with one near-perfect
        # build-defining roll beside poor filler is what the market pays
        # for, and an average of 47% hides it completely.
        best = priced.best_roll_pct
        band = ("well rolled" if priced.roll_pct >= 0.75
                else "poorly rolled" if priced.roll_pct <= 0.25 else "average roll")
        if best is not None and best >= 0.75 and priced.roll_pct < 0.75:
            band = f"average overall, best {best * 100:.0f}th"
        # The index price is a floor across all copies.
        out.append(f"  rolls      {priced.roll_pct * 100:.0f}th percentile ({band})"
                   + (": worth more than the index" if priced.roll_pct >= 0.75 else ""))
    return out


# How long the seller is willing to wait, on the "list at" row.
WAITS = ((3, "in 3d"), (7, "in 7d"), (14, "in 14d"))
# The mods' worth over the low, past which too few sales were seen to say
# which of the two is right. About one rare in five is that far apart.
FAR_APART = 64


def list_at_lines(priced: PricedItem, rates: dict[str, float]) -> list[str]:
    """What to ask for the time the seller will wait.

    Off the cheapest comparable whenever a search found one, a dump listing
    included: over 536 rares followed for up to 48 hours it told what left far
    better than the mods' worth, and better than the 25th even under a dump.
    """
    if priced.source == "trade" and priced.price_ex:
        source, price = "low", priced.price_ex
    else:
        source, price = "mods", priced.worth.price_ex
    asks = [ask_for(days, price, source) for days, _ in WAITS]
    week = week_range(price, source)
    if week is None or None in asks:
        return []
    said = [roughly(ask, rates) for ask in asks]
    low, high = (roughly(ex, rates) for ex in week)
    unit = said[1].rpartition(" ")[2]
    if low.endswith(f" {unit}") and high.endswith(f" {unit}"):
        low, high = low.removesuffix(f" {unit}"), high.removesuffix(f" {unit}")
    said[1] += f" ({low} to {high})"        # how rough the week's ask is
    lines = ["  list at    " + " · ".join(
        f"{ask} {wait}" for ask, (_, wait) in zip(said, WAITS))
        + f" · even odds, by the {source}"]
    # A low of 1 ex under mods worth 3 divines: a price can come down later,
    # a sale cannot be undone.
    worth = priced.worth.price_ex
    if worth > FAR_APART * price:
        lines.append(f"{INDENT}{UNSEARCHED}the mods say {roughly(ask_for(7, worth), rates)} "
                     f"for a week: try that first{RESET}")
    return lines
