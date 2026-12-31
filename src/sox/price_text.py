"""How a price reads on a terminal: its unit, its rounding, its colour."""

from __future__ import annotations

import math

# The market row is the answer; everything else on screen explains it.
# The query the price rests on is blue; the mods it does not rest on are dim.
BLUE = "\033[94m"
MARKET = "\033[1;33m"
# Priced in divine, the same colour is worn inside out. A divine price is the
# one worth spotting while a watch session scrolls past, and inverting the row
# reads from across the room where a second hue would just be another colour.
MARKET_DIV = "\033[1;33;7m"
# The dump listing at the bottom of a skewed book. Lit like the other two it
# reads as a price; dimmed, it reads as what it is: the one not to trade on.
DIM = "\033[2m"
RESET = "\033[0m"
# The mods the price does NOT account for are the reason to doubt the
# number, so they are lit, not dimmed into the margin. Bright red.
UNSEARCHED = "\033[91m"

# The figures the "list at" row may read, times a power of ten.
ROUND = (1, 1.5, 2, 3, 4, 5, 6, 8, 10)

# Exalted and divine only. Chaos does sit between them in PoE2 — about 33 ex
# against divine's 340 — but nobody quotes an item in chaos, so pricing into
# it is a conversion the reader has to undo.
PRICE_UNITS = (("divine", "div"),)


def fmt_price(ex: float | None, rates: dict[str, float]) -> str:
    """One currency, the largest that still reads as at least one of them.

    "1,600 ex (5.0 div)" made you convert in your head to compare against a
    market that quotes divine. The unit a price is quoted in IS information.
    """
    if ex is None:
        return "—"
    for code, label in PRICE_UNITS:
        rate = rates.get(code) or 0.0
        if rate > 0 and ex >= rate:
            return f"{_round(ex / rate)} {label}"
    return f"{_round(ex)} ex"


def fmt_row(values: list[float | None], rates: dict[str, float]) -> list[str]:
    """Several prices in ONE unit, chosen from the first of them.

    Per-value units made a row unreadable: "low 9 ex · 25th 32.23 ex · median
    3.5 chaos" is ascending, but you have to know chaos is 33 ex to see it.
    The row exists to be compared across, so it gets one scale.

    Anchored on the low rather than the largest value, because the largest
    pushes the low into fractions — "0.27 chaos · 0.96 chaos · 3.5 chaos"
    reads worse than "9 ex · 32.23 ex · 117 ex".
    """
    real = [v for v in values if v is not None]
    if not real:
        return ["—" for _ in values]
    anchor = real[0]
    for code, label in PRICE_UNITS:
        rate = rates.get(code) or 0.0
        if rate > 0 and anchor >= rate:
            return [f"{_round(v / rate)} {label}" if v is not None else "—"
                    for v in values]
    return [f"{_round(v)} ex" if v is not None else "—" for v in values]


def _round(value: float) -> str:
    if 0 < value < 0.005:
        # An augmentation is a price, and "0 ex" reads as worth nothing.
        return "<0.01"
    if value >= 100:
        return f"{value:,.0f}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def price_colour(price: str) -> str:
    """The colour of a formatted price: a divine one stands out."""
    return MARKET_DIV if price.endswith(" div") else MARKET


def about(ex: float, rates: dict[str, float]) -> str:
    """Two figures, in the currency it would be listed in: the estimate is
    not good for a third."""
    rate = rates.get("divine") or 0.0
    in_divine = rate > 0 and ex >= rate
    value = float(f"{ex / rate if in_divine else ex:.2g}")
    return f"{value:,.6g} {'div' if in_divine else 'ex'}"


def roughly(ex: float, rates: dict[str, float]) -> str:
    """The nearest round figure, in the currency it would be listed in. What
    to ask for a sale is known to within half as much either way, and
    "16.8 div" would read as a measurement."""
    rate = rates.get("divine") or 0.0
    in_divine = rate > 0 and ex >= rate
    value = ex / rate if in_divine else ex
    power = 10.0 ** math.floor(math.log10(value))
    value = power * min(ROUND, key=lambda step: abs(math.log(value / power / step)))
    return f"{value:,.6g} {'div' if in_divine else 'ex'}"
