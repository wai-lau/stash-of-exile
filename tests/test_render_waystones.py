"""How a waystone reads on screen: its score, its sale price and its dangers."""

import pytest

from sox.report import PricedItem, render
from sox.valuation.classify import ItemClass

# Live rates. Chaos is present in the table but never quoted into.
RATES = {"exalted": 1.0, "chaos": 33.4, "divine": 340.6}
ITEM = {"name": "Doom Shield", "baseType": "Tower Shield", "ilvl": 70}

ROWS = (
    ("+96 to maximum Life", 3, "defence"),
    ("+145 to Evasion Rating", None, "filter"),
    ("+8% to Fire Resistance", 0, ""),
)


def test_a_waystone_names_the_stats_the_search_rested_on():
    """Every mod on a waystone scores +0, so without this line the report
    shows a market row resting on nothing at all."""
    priced = PricedItem(
        name="Terror Panorama", item_class=ItemClass.ENDGAME, price_ex=12.5,
        source="trade", tag="exact", listings=9, median_ex=12.5, p25_ex=12.5,
        map_stats=("tier 14+", "drop chance 75%+"),
    )
    text = render(ITEM, priced, RATES)
    assert "searched   tier 14+  ·  drop chance 75%+" in text


def test_a_waystones_search_reads_as_one_row():
    """Two rows both called "searched" read as two searches."""
    priced = PricedItem(
        name="Terror Panorama", item_class=ItemClass.ENDGAME, price_ex=12.5,
        source="trade", tag="exact", listings=9, median_ex=12.5, p25_ex=12.5,
        query_stats=("rare",), map_stats=("tier 14+", "drop chance 75%+"),
    )
    text = render(ITEM, priced, RATES)
    assert "  searched   \033[94mrare\033[0m  ·  tier 14+  ·  drop chance 75%+\n" in text
    assert text.count("searched") == 1


def test_a_waystones_totals_stay_when_a_buyer_is_named():
    priced = PricedItem(
        name="Terror Panorama", item_class=ItemClass.ENDGAME, price_ex=12.5,
        source="trade", tag="exact", listings=9, median_ex=12.5, p25_ex=12.5,
        searched_group="defence", searched_stats=("life",), query_stats=("rare",),
        map_stats=("tier 14+",),
    )
    text = render(ITEM, priced, RATES)
    assert "  searched   as defence\n" in text and "             tier 14+\n" in text


def test_a_waystone_prints_its_loot_score_and_verdict():
    """The tooltip shows four totals and no opinion; the score is the
    opinion, and it sits with the stats the search rested on."""
    priced = PricedItem(
        name="Ghost Expedition", item_class=ItemClass.ENDGAME, price_ex=12.5,
        source="trade", tag="exact", listings=9, median_ex=12.5, p25_ex=12.5,
        map_stats=("tier 15+", "item rarity 24%+"),
        loot=(55, "run it"),
    )
    text = render(ITEM, priced, RATES)
    # The number alone, bold, in the band's colour — the word was the colour.
    assert "  loot       \033[94m55\033[0m" in text
    assert "run it" not in text


def test_a_stone_for_sale_says_which_total_sells_it():
    """The loot score is poor and the market buys it anyway, and the row
    says on what."""
    priced = PricedItem(
        name="Empyrean Beacon", item_class=ItemClass.ENDGAME, price_ex=260.0,
        source="trade", tag="exact", listings=10, median_ex=275.0, p25_ex=270.0,
        map_stats=("tier 15+", "item rarity 84%+"),
        loot=(59, "run it"), sale=("item rarity 84% clears 60",),
    )
    text = render(ITEM, priced, RATES)
    assert "sell — item rarity 84% clears 60" in text


@pytest.mark.parametrize("change,row", [
    ({}, "107\033[0m  ·  250 ex, sell it"),
    ({"price_ex": 15.0}, "107\033[0m  ·  15 ex, run it"),
    # Nothing as good on all of them is listed: worth at least that.
    ({"map_stats": ("tier 15+", "monster rarity 70%+")}, "107\033[0m  ·  250 ex or more, sell it"),
    # One seller's low under a dear market: the 25th is the price.
    ({"price_ex": 1.0, "p25_ex": 250.0, "skewed": True}, "107\033[0m  ·  250 ex, sell it"),
    # The tier's price is not this stone's.
    ({"source": "exchange", "tag": "waystone"}, "107\033[0m\n"),
    ({"tag": "waystone-floor"}, "107\033[0m\n"),
])
def test_a_stone_worth_running_shows_its_sale_price_beside_its_score(change, row):
    """Owner rule, 2026-12-26. The price, and whether it beats running it."""
    from pathlib import Path

    from sox import itemtext

    stone = itemtext.parse(
        (Path(__file__).parent / "fixtures" / "items" / "JuicyMap.txt").read_text())
    priced = PricedItem(**{**dict(
        name="Stone", item_class=ItemClass.ENDGAME, price_ex=250.0, source="trade",
        tag="exact", listings=10, median_ex=260.0, p25_ex=255.0,
        map_stats=("tier 15+", "item rarity 20%+", "pack size 20%+", "monster rarity 70%+",
                   "effectiveness 20%+"), loot=(107, "chase")), **change})
    assert row in render(stone, priced, RATES) + "\n"


def test_the_loot_bands_are_colours():
    """reroll grey, run it blue, juice it yellow, chase orange — bold only
    from yellow up, so the good ones stand out at a glance."""
    from sox.report import LOOT_COLOURS

    assert LOOT_COLOURS == {
        "reroll": "\033[90m", "run it": "\033[94m",
        "juice it": "\033[1;33m", "chase": "\033[1;38;2;255;140;0m",
    }
    for verdict, colour in LOOT_COLOURS.items():
        priced = PricedItem(
            name="Stone", item_class=ItemClass.ENDGAME, price_ex=6.0,
            source="exchange", tag="waystone", loot=(25, verdict),
        )
        assert f"  loot       {colour}25\033[0m" in render(ITEM, priced, RATES)


def test_a_sixteens_floor_says_it_is_one():
    priced = PricedItem(
        name="Blight Crypt", item_class=ItemClass.ENDGAME, price_ex=29.0, source="trade",
        tag="waystone-floor", reason="", listings=10, matches=7707,
        median_ex=29.0, p25_ex=29.0, map_stats=("tier 16+",),
    )
    out = render(ITEM, priced, RATES)
    assert "the cheapest of its tier is the floor, yours is worth more" in out
    assert "waystone-floor" not in out, "an internal name on the screen"


def test_a_stone_priced_off_the_book_as_a_floor_says_so():
    priced = PricedItem(
        name="Blasted Control", item_class=ItemClass.ENDGAME, price_ex=24.0,
        source="exchange", tag="waystone-floor", offers=39, stock=2501,
        ask_ex=24.0, loot=(83, "juice it"),
        map_stats=("tier 16+", "monster rarity 32%+"),
    )
    text = render(ITEM, priced, RATES)
    # A stone for sale is searched on the totals that sell it, not on all five.
    assert "no stone at least as good on the totals searched is listed" in text
    assert "floor" in text


def test_a_waystone_has_no_coherence_line():
    """Its mods are difficulty; a cluster of them serves no buyer."""
    priced = PricedItem(
        name="Stone", item_class=ItemClass.ENDGAME, price_ex=6.0,
        source="exchange", tag="waystone", loot=(65, "run it"),
        breakdown=ROWS,
    )
    assert "coherence" not in render(ITEM, priced, RATES)


def test_a_waystones_deadly_mods_are_called_out_one_per_row():
    """Red, one per row like the unsearched mods; the risky tier stays off
    the report — the loot score says nothing about whether the map can be
    run, and only the killers are worth a line."""
    from sox.price_text import DIM, RESET, UNSEARCHED

    item = {
        "itemClass": "Waystones", "rarity": "Rare", "baseType": "Waystone (Tier 15)",
        "explicitMods": ["-8% maximum Player Resistances",
                         "Monsters have 15% increased Attack, Cast and Movement Speed",
                         "Monster Damage Penetrates 14% Elemental Resistances",
                         "+30% Monster Elemental Resistances"],
    }
    priced = PricedItem(
        name="Stone", item_class=ItemClass.ENDGAME, price_ex=6.0,
        source="exchange", tag="waystone", loot=(65, "run it"),
    )
    text = render(item, priced, RATES)
    assert (f"  danger     {UNSEARCHED}-8% maximum Player Resistances{RESET}\n"
            f"             {UNSEARCHED}Monster Damage Penetrates 14% Elemental Resistances{RESET}\n"
            f"             {DIM}1 risky{RESET}") in text
    assert "Movement Speed" not in text, "risky is counted, not shown"
    assert "Monster Elemental Resistances" not in text


def test_risky_mods_alone_are_a_count():
    from sox.price_text import DIM, RESET

    item = {
        "itemClass": "Waystones", "rarity": "Rare", "baseType": "Waystone (Tier 15)",
        "explicitMods": ["Monsters have 15% increased Attack, Cast and Movement Speed",
                         "Players gain 31% reduced Flask Charges",
                         "+30% Monster Elemental Resistances"],
    }
    priced = PricedItem(
        name="Stone", item_class=ItemClass.ENDGAME, price_ex=6.0,
        source="exchange", tag="waystone", loot=(65, "run it"),
    )
    assert f"  danger     {DIM}2 risky{RESET}" in render(item, priced, RATES)


def test_a_stone_priced_off_the_book_while_the_search_is_down_says_so():
    priced = PricedItem(
        name="Stone", item_class=ItemClass.ENDGAME, price_ex=6.0,
        source="exchange", tag="waystone", loot=(83, "juice it"), search_down=1700.0,
    )
    assert "search down, 28 min left — priced without it" in render(ITEM, priced, RATES)
