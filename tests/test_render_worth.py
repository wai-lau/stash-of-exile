"""How a rare reads on screen: what its mods are worth and what to ask."""

import pytest

from sox.report import PricedItem, render
from sox.valuation.classify import ItemClass
from sox.valuation.worth import Worth

# Live rates. Chaos is present in the table but never quoted into.
RATES = {"exalted": 1.0, "chaos": 33.4, "divine": 340.6}
ITEM = {"name": "Doom Shield", "baseType": "Tower Shield", "ilvl": 70}


def _traded(**kwargs):
    fields = dict(
        name="Behemoth Finger", item_class=ItemClass.GEAR, price_ex=1.0,
        source="trade", tag="exact", listings=9, matches=9,
        median_ex=45.0, p25_ex=20.0, confidence="firm",
        item_class_name="Rings", category="accessory.ring",
    )
    return PricedItem(**{**fields, **kwargs})


def _list_at(**kw) -> list[str]:
    """The "list at" row and the line under it, for a rare worth 2 div."""
    fields = dict(name="Doom Shield", item_class=ItemClass.GEAR, price_ex=None,
                  source="unpriced", tag="mods-only",
                  worth=Worth(681.2, (), (), 4.0, 700, "2026-12-25"))
    body = render(ITEM, PricedItem(**{**fields, **kw}), RATES).split("\n")
    at = next(i for i, line in enumerate(body) if line.startswith("  list at"))
    return body[at:at + 2]


def test_two_mods_for_one_buyer_are_not_reported_as_a_cluster():
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="exact", listings=9, median_ex=12.5, p25_ex=12.5,
        coherence_group="defence", coherence_count=2,
    )
    assert "coherence" not in render(ITEM, priced, RATES)


def test_the_mods_row_says_what_moves_the_price_and_what_to_ask():
    """The estimate, its spread, the mods behind it, and an ask per wait."""
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=None,
        source="unpriced", tag="unpriced:above-market",
        worth=Worth(681.2, (("+96 to maximum Life", 2.04), ("+8% to Fire Resistance", 1.02)),
                    ("Gain 5 Rage",), 4.0, 700, "2026-12-25"),
    )
    text = render(ITEM, priced, RATES)
    assert "2 div" in text and "half of such items ask 170 ex to 8 div" in text
    assert "x2.0  +96 to maximum Life" in text
    assert "Fire Resistance" not in text, "a mod that moves nothing is not named"
    assert "not counted: Gain 5 Rage" in text
    assert "to sell in 3 days" in text and "in two weeks" in text
    assert "go by the mods above" in text, "no comparable, but not no answer"


def test_the_ask_follows_the_cheapest_listing_when_a_search_found_one():
    """It predicts a sale far better than the mods do, up or down: the same
    item is asked at 80 ex or at 8 div by what its comparables cost."""
    found = dict(source="trade", tag="exact", listings=10, matches=145)
    row, basis = _list_at(price_ex=20.0, p25_ex=30.0, median_ex=60.0, **found)
    assert row == ("  list at    about 40 ex to sell in 3 days  ·  80 ex in a week"
                   "  ·  150 ex in two weeks")
    assert basis == ("             even odds, going by the low  ·  rough: the week price "
                     "could be 60 ex to 150 ex")
    row, _ = _list_at(price_ex=681.2, p25_ex=700.0, median_ex=800.0, **found)
    assert "about 4 div to sell in 3 days  ·  8 div in a week  ·  15 div" in row


def test_a_low_far_under_the_mods_says_to_try_the_mods_price_first():
    """Mods worth 2 div over a low of 1 ex: too few such sales were seen to
    side with either, and an item sold at 4 ex is gone."""
    found = dict(source="trade", tag="relaxed:4", listings=10, matches=4000,
                 p25_ex=1.0, median_ex=2.0)
    row, basis = _list_at(price_ex=1.0, **found)
    assert "2 ex to sell in 3 days  ·  4 ex in a week" in row
    assert basis == ("             even odds, going by the low  ·  \033[91mthe mods say "
                     "4 div for a week: try that first\033[0m")
    assert "try that first" not in _list_at(price_ex=681.2 / 60, **found)[1]


@pytest.mark.parametrize("tag", ["mods-only", "unpriced:above-market"])
def test_the_ask_follows_the_mods_when_no_listing_was_found(tag):
    row, basis = _list_at(tag=tag)
    assert row == ("  list at    about 1 div to sell in 3 days  ·  4 div in a week"
                   "  ·  10 div in two weeks")
    assert basis == ("             even odds, going by the mods  ·  rough: the week price "
                     "could be 3 div to 5 div")


def test_a_rough_ask_reads_as_a_round_figure():
    """The week's ask is known to within about half as much either way, so
    16.8 div would promise what nobody measured."""
    from sox.price_text import roughly

    assert [roughly(ex, {}) for ex in (0.42, 1, 1.3, 4.2, 9.3, 42, 168, 13_700)] == [
        "0.4 ex", "1 ex", "1.5 ex", "4 ex", "10 ex", "40 ex", "150 ex", "15,000 ex"]
    assert roughly(16.8 * 340.6, RATES) == "15 div"


def test_the_session_total_counts_a_rare_at_its_mods_price():
    """Its cheapest comparable is typically ten times under the real ask."""
    from sox.watch import Session

    worth = Worth(681.2, (), (), 4.0, 700, "2026-12-25")
    session = Session()
    for priced in (_traded(worth=worth),
                   PricedItem(name="No comparable", item_class=ItemClass.GEAR,
                              price_ex=None, source="unpriced",
                              tag="unpriced:above-market", worth=worth),
                   _traded()):
        session.record(priced.name, priced.counted_ex, 0)
    assert session.total_ex == 681.2 * 2 + _traded().price_ex
    assert (session.priced, session.unpriced) == (3, 0)
