"""The report's rows about money: the price, and what the mods say of it.

They come last on the screen: the rows above explain how the number was
arrived at, and the number is what you read off the end.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sox.price_text import (
    BLUE,
    DIM,
    MARKET,
    RESET,
    UNSEARCHED,
    about,
    fmt_price,
    fmt_row,
    price_colour,
    roughly,
)
from sox.valuation.candidates import score_needed
from sox.valuation.trade_pricer import SEARCH_CAP
from sox.valuation.unidentified import RUNG_NAMES, is_unidentified
from sox.valuation.worth import Worth, ask_for, week_range

if TYPE_CHECKING:
    from sox.report import PricedItem

# Why nothing priced it, for the tags that have no line of their own.
UNPRICED = {
    "unpriced:no-book": "nobody trades this tier in bulk",
    "unpriced:book-closed": "a stone like this is priced off its tier's bulk offers",
    "unpriced:unknown-class": "sox does not know this kind of item",
    "unpriced:no-index": "the price index does not list it",
}


def _why_unpriced(tag: str | None) -> str:
    kind, _, name = (tag or "").rpartition(":")
    if kind == "unpriced:no-category":
        return f"sox does not know where the trade site files {name!r}"
    return UNPRICED.get(tag or "", tag or "unknown")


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
        out.append("  price      no comparable listing")
        out.append("             nothing at least as good is listed — "
                     + ("go by the mods above" if priced.worth is not None else
                        "price this one by hand, it may be the good one"))
    elif priced.tag == "mods-only":
        out.append("  price      not searched — go by the mods above")
    elif priced.tag == "unpriced:unidentified":
        out.append("  price      not searched — identify it first")
    elif priced.tag == "unpriced:not-traded-unidentified":
        out.append("  price      not traded unidentified — nobody lists this base")
        out.append("             identify it to see what it is worth")
    elif priced.tag == "unpriced:search-down":
        out.append(f"  price      not priced — search down, "
                   f"{priced.search_down / 60:.0f} min left"
                   + (": go by the mods above" if priced.worth is not None else ""))
    else:
        out.append(f"  price      not priced — {_why_unpriced(priced.tag)}")
    return out


def _market_lines(item: dict, priced: PricedItem, rates: dict[str, float]) -> list[str]:
    out: list[str] = []
    # Put a weak sample FIRST and in capitals. Buried under the numbers it
    # reads as a footnote, and the number gets believed anyway.
    if priced.confidence == "very-thin":
        out.append(f"  !! GUESS   only {priced.listings} comparable listing"
                     f"{'s' if priced.listings != 1 else ''} exist — "
                     "this is NOT a price")
    elif priced.confidence == "thin":
        out.append(f"  !! THIN    only {priced.listings} comparable listings — "
                     "treat the number as a rough bound")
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
    # `listings` is only ever the cheapest handful — one fetch call is
    # enough to find the low end, so it reads 10 for anything with a real
    # market. The match count is the number that says whether the price is
    # supported, so lead with it.
    floor = priced.tag == "waystone-floor"
    tag = "by tier alone" if floor else priced.tag
    if priced.matches and priced.matches > priced.listings:
        found = f"cheapest {priced.listings} of {priced.matches:,} listings, {tag}"
    else:
        found = f"{priced.listings} listings, {tag}"
    # A replayed price cost no API call and can be stale, which is worth
    # a word — but not a row of its own.
    if priced.from_cache:
        found += ", cached"
    out.append(f"             {found}")
    # Past the cap the trade engine truncates BEFORE sorting. Measured
    # live: tier 15+ alone floored at 3 ex while the strictly narrower
    # tier 15+, rarity 24+ floored at 1 — impossible in one market unless
    # each "cheapest" is the cheapest of a different sample. It is.
    if priced.matches >= SEARCH_CAP:
        out.append("             every search past the cap reads a sample — "
                     "the low is its floor, not the market's")
    if floor:
        out.append("             no stone at least as good on the totals searched is listed")
        out.append("             the cheapest of its tier is the floor, yours is worth more")
    if priced.rune_inflated:
        out.append(f"             {priced.rune_inflated} skipped — met your "
                     "numbers only with their runes")
    if priced.relax_used:
        out.append("             found only after widening, so these comparables")
        out.append("             are weaker than your item — read the price as a floor")
    out += _tighter_lines(item, priced, rates)
    # Last, with the other caveats: the numbers are the answer, and this
    # says how to read them. Live, a ring whose comparables ran 1 / 20 /
    # 45 ex was reported as a 1 ex item, and four items priced that way
    # totalled 4 ex for the session.
    if priced.skewed and priced.price_ex and priced.median_ex:
        times = priced.median_ex / priced.price_ex
        out.append(f"             the low is {times:,.0f}x under the median — "
                     "read the 25th as the price")
    return out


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
        found = f"{matches} listing" + ("" if matches == 1 else "s")
        if prices:
            found += " — " + ", ".join(fmt_row(list(prices), rates))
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
        out.append("             ask only — nobody is bidding for these")
    # A fills price rests on completed trades, not listings — the one
    # measurement bait cannot touch — and the row says which it is.
    if priced.quoted == "fills":
        out.append(f"             the game's own exchange — "
                     f"{priced.traded_ex:,.0f} ex of it traded in the "
                     "last snapshot")
    # Rerouted here from a search that hit the search cap, where the sort
    # reads only a kept sample. Said out loud, or the exchange row makes
    # the item look like it was never searchable at all.
    # A stone worth juicing whose search found nothing: what is listed
    # is all worse than it on some total, so the book by tier is a
    # floor, not a price.
    if priced.tag == "waystone-floor":
        out.append("             no stone at least as good on the totals searched is listed")
        out.append("             the tier's book is the floor, yours is worth more")
    if priced.tag == "capped-search":
        out.append("             the item search capped at 100,000 and reads "
                     "a sample — this is the bulk book instead")
    return out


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
        out.append("             thin market — index price is weak evidence")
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
        out.append(f"  rolls      {priced.roll_pct * 100:.0f}th percentile "
                     f"({band})")
        if priced.roll_pct >= 0.75:
            out.append("             the index price is a floor across all "
                         "copies; yours is better than most")
    return out


# Mods worth naming on the mods row: the ones that move the price most.
TOP_MODS = 3
# A mod that moves the price by less than this says nothing worth a line.
WORTH_NAMING = 1.15
# How long the seller is willing to wait, on the "list at" row.
WAITS = ((3, "to sell in 3 days"), (7, "in a week"), (14, "in two weeks"))
# The mods' worth over the low, past which too few sales were seen to say
# which of the two is right. About one rare in five is that far apart.
FAR_APART = 64


def worth_lines(worth: Worth, rates: dict[str, float]) -> list[str]:
    """What the mods ask for elsewhere, and which of them make the price."""
    value = worth.price_ex
    shown, low, high = (about(v, rates) for v in
                        (value, value / worth.miss, value * worth.miss))
    lines = [f"  mods       about {MARKET}{shown}{RESET} by the mods alone  ·  "
             f"half of such items ask {low} to {high}"]
    named = [row for row in worth.rows if row[1] >= WORTH_NAMING][:TOP_MODS]
    lines += [f"             {BLUE}x{times:.1f}  {text}{RESET}" for text, times in named]
    if worth.unmeasured:
        lines.append(f"             {UNSEARCHED}not counted: "
                     f"{', '.join(worth.unmeasured)}{RESET}")
    return lines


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
    low, high = (roughly(ex, rates) for ex in week)
    doubt = f"rough: the week price could be {low} to {high}"
    # A low of 1 ex under mods worth 3 divines: a price can come down later,
    # a sale cannot be undone.
    worth = priced.worth.price_ex
    if worth > FAR_APART * price:
        doubt = (f"{UNSEARCHED}the mods say {roughly(ask_for(7, worth), rates)} "
                 f"for a week: try that first{RESET}")
    return ["  list at    about " + "  ·  ".join(
                f"{roughly(ask, rates)} {wait}" for ask, (_, wait) in zip(asks, WAITS)),
            f"             even odds, going by the {source}  ·  {doubt}"]
