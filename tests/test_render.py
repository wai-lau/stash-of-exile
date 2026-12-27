"""Rendering must survive every price outcome.

A leftover two-value unpack in the unpriced branch crashed on any item that
came back without a price, while every priced item rendered fine.
"""

import pytest

from sox.report import PricedItem, render
from sox.valuation.classify import ItemClass
from sox.valuation.worth import Worth

# Live rates. Chaos is present in the table but never quoted into.
RATES = {"exalted": 1.0, "chaos": 33.4, "divine": 340.6}

ITEM = {"name": "Doom Shield", "baseType": "Tower Shield", "ilvl": 70}
ROWS = (
    ("+96 to maximum Life", 3, "defence"),
    ("+145 to Evasion Rating", None, "filter"),
    ("+8% to Fire Resistance", 0, ""),
)


@pytest.mark.parametrize("tag,price", [
    ("junk", None),
    ("unpriced:no-index", None),
    ("unpriced:unknown-class", None),
    ("unpriced:above-market", None),
    ("exact", 12.5),
    ("relaxed:2", 12.5),
])
def test_render_handles_every_outcome(tag, price):
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=price,
        source="trade" if price else "unpriced", tag=tag, reason="score 4",
        score=4, breakdown=ROWS, listings=3 if price else 0,
        median_ex=price, p25_ex=price, item_class_name="Shields",
        category="armour.shield",
    )
    text = render(ITEM, priced, RATES)
    assert "Doom Shield" in text
    assert "armour.shield" in text


def test_the_score_section_gives_way_to_unsearched_mods():
    """The query lines already show what the search rests on; the only mod
    news left is what it does NOT rest on."""
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="exact", reason="score 4", score=4,
        breakdown=ROWS, listings=9, median_ex=12.5, p25_ex=12.5,
        unsearched=(("+8% to Fire Resistance", "widened away"),),
    )
    text = render(ITEM, priced, RATES)
    assert "score      4" not in text
    assert "+145 to Evasion Rating" not in text, "breakdown rows are gone"
    assert "+8% to Fire Resistance" in text
    assert any(l.startswith("  unsearched") for l in text.splitlines())
    assert "(widened away)" in text


def test_no_unsearched_section_when_everything_was_searched():
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="exact", reason="score 4", score=4,
        breakdown=ROWS, listings=9, median_ex=12.5, p25_ex=12.5,
    )
    assert "unsearched" not in render(ITEM, priced, RATES)


def test_the_market_block_is_the_last_thing_rendered():
    """The score and coherence explain how the number was arrived at; the
    number is what you read off the end."""
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=1600.0,
        source="trade", tag="exact", listings=10, matches=196,
        median_ex=4480.0, p25_ex=2240.0, score=4, breakdown=ROWS,
        searched_group="defence", searched_stats=("# to maximum Life",),
        coherence_group="defence", coherence_count=4,
        worth=Worth(500.0, (("+96 to maximum Life", 2.0),), (), 3.0, 700, "2026-12-25"),
    )
    import re

    body = render(ITEM, priced, RATES).split("\n")
    # Labelled rows open a section; everything else is that section's detail.
    labels = [re.match(r"  (\w+)", l).group(1) for l in body
              if re.match(r"  \w", l)]
    assert labels[-1] == "market", labels
    assert labels[:-1] == ["type", "searched", "coherence", "mods", "list"]
    assert "score" not in labels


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


def test_a_bulk_priced_commodity_says_why_the_search_was_dropped():
    """A waystone rerouted to the bulk book must say what happened to its
    search, or the exchange row reads as if the item were never searchable."""
    priced = PricedItem(
        name="Rotting Navigation", item_class=ItemClass.ENDGAME, price_ex=5.0,
        source="exchange", tag="capped-search", offers=39, stock=5150,
        ask_ex=5.0, item_class_name="Waystones",
    )
    text = render(ITEM, priced, RATES)
    assert "capped" in text and "bulk" in text


def test_a_fills_price_names_the_game_exchange():
    """A price read off the game's own exchange rests on trades, not
    listings, and the row has to say which measurement it is."""
    priced = PricedItem(
        name="Masterwork Rune", item_class=ItemClass.GEM, price_ex=260.0,
        source="exchange", tag=None, quoted="fills", traded_ex=38_000.0,
    )
    text = render(ITEM, priced, RATES)
    assert "game's own exchange" in text
    assert "38,000" in text


def test_a_capped_search_says_its_low_is_a_sample():
    """Measured live: tier 15+ alone floored at 3 ex while the strictly
    narrower tier 15+, rarity 24+ floored at 1 — impossible in one market.
    Past 10,000 matches the trade engine truncates BEFORE sorting, so the
    cheapest of a capped search is the floor of a sample."""
    priced = PricedItem(
        name="Forgotten Intent", item_class=ItemClass.ENDGAME, price_ex=3.0,
        source="trade", tag="exact", listings=10, matches=10_000,
        median_ex=3.0, p25_ex=3.0,
    )
    assert "sample" in render(ITEM, priced, RATES)


def test_an_uncapped_search_needs_no_sample_note():
    priced = PricedItem(
        name="Forgotten Intent", item_class=ItemClass.ENDGAME, price_ex=3.0,
        source="trade", tag="exact", listings=10, matches=9_999,
        median_ex=3.0, p25_ex=3.0,
    )
    assert "sample" not in render(ITEM, priced, RATES)


def test_a_price_is_quoted_in_one_currency():
    """"1,600 ex (5.0 div)" made you convert in your head to compare against a
    market that quotes divine. In PoE2 chaos sits BETWEEN exalted and divine,
    so it is a real middle rung rather than a fraction."""
    from sox.report import fmt_price

    assert fmt_price(0.5, RATES) == "0.5 ex"
    assert fmt_price(26.5, RATES) == "26.5 ex"
    # Chaos is in the rate table but is never quoted into: nobody prices an
    # item in chaos, so it would be a conversion the reader has to undo.
    assert fmt_price(120.0, RATES) == "120 ex"
    assert fmt_price(1600.0, RATES) == "4.7 div"
    assert fmt_price(150000.0, RATES) == "440 div"
    assert fmt_price(None, RATES) == "—"
    # No divine rate yet: fall through rather than crash.
    assert fmt_price(1600.0, {"exalted": 1.0}) == "1,600 ex"


def test_a_market_row_is_quoted_in_one_unit():
    """"low 9 ex · 25th 32.23 ex · median 3.5 chaos" is ascending, but you
    have to know chaos is 33 ex to see it. The row exists to be compared
    across, so it gets one scale."""
    from sox.report import fmt_row

    assert fmt_row([9.0, 32.23, 117.0], RATES) == ["9 ex", "32.23 ex", "117 ex"]
    assert fmt_row([1600.0, 2240.0, 4480.0], RATES) == [
        "4.7 div", "6.58 div", "13.15 div"]
    # Anchored on the low: the largest would render this row in divine and
    # turn the low into "0.03 div".
    assert fmt_row([9.0, 32.23, 4480.0], RATES)[0] == "9 ex"
    assert fmt_row([None, None, None], RATES) == ["—", "—", "—"]


def test_a_divine_market_row_wears_the_colour_inside_out():
    """The unit a price is quoted in is information; so is spotting it.

    A watch session scrolls, and the divine prices are the ones worth
    catching. Inverting the row it already uses beats introducing a second
    colour that then has to be learned.
    """
    from sox import report

    rates = {"exalted": 1.0, "divine": 358.0}
    div = report.render({"typeLine": "Mace"}, PricedItem(
        name="Mace", item_class=ItemClass.GEAR, price_ex=716.0, source="trade",
        tag="exact", listings=10, median_ex=1074.0), rates)
    ex = report.render({"typeLine": "Mace"}, PricedItem(
        name="Mace", item_class=ItemClass.GEAR, price_ex=12.0, source="trade",
        tag="exact", listings=10, median_ex=20.0), rates)
    assert report.MARKET_DIV in div and "2 div" in div
    assert report.MARKET_DIV not in ex and report.MARKET in ex


def test_only_the_amounts_are_lit():
    """"low", "25th" and "median" are labels. A row lit end to end makes them
    compete with the numbers they name."""
    from sox import report

    row = next(line for line in report.render({"typeLine": "Mace"}, PricedItem(
        name="Mace", item_class=ItemClass.GEAR, price_ex=12.0, source="trade",
        tag="exact", listings=10, p25_ex=18.0, median_ex=20.0,
    ), {"exalted": 1.0, "divine": 358.0}).splitlines() if "market" in line)

    for label in ("low", "25th", "median", "·"):
        assert f"{report.RESET}{label}" not in row, label
    assert row.count(f"{report.MARKET}12 ex{report.RESET}") == 1
    assert f"{report.MARKET}18 ex{report.RESET}" in row
    assert f"{report.MARKET}20 ex{report.RESET}" in row
    assert "  market     low " in row, "the labels carry no escape of their own"


def _traded(**kwargs):
    fields = dict(
        name="Behemoth Finger", item_class=ItemClass.GEAR, price_ex=1.0,
        source="trade", tag="exact", listings=9, matches=9,
        median_ex=45.0, p25_ex=20.0, confidence="firm",
        item_class_name="Rings", category="accessory.ring",
    )
    return PricedItem(**{**fields, **kwargs})


def test_a_dump_listing_is_marked_in_the_row_it_sits_in():
    """1 ex against a 45 ex median is somebody dumping, not the market.

    The row leads with that 1 ex, so the row itself has to say which of its
    three numbers to read.
    """
    text = render(ITEM, _traded(skewed=True), RATES)
    market = next(line for line in text.splitlines() if "market" in line)
    assert "(dump)" in market
    assert "45x" in text.replace("×", "x"), "say how far under it sits"


def test_the_rungs_tighter_than_the_price_are_shown_with_their_listings():
    """The price is the firm rung's; the rungs above it, too thin to price
    on, are what the buyer of THIS item would see — one belt at 35 divine
    is a result, and so is nothing at all."""
    priced = PricedItem(
        name="Eagle Scarab", item_class=ItemClass.GEAR, price_ex=1.0,
        source="trade", tag="relaxed:3", listings=10, matches=124,
        median_ex=4.5, p25_ex=2.0, relax_used=3,
        rungs=((7, 0, ()), (5, 1, (3406.0,)), (4, 3, (12.0, 15.0, 40.0))),
    )
    text = render(ITEM, priced, RATES)
    lines = text.splitlines()
    assert "  tighter    all 7 stats   0 listings" in lines
    assert "             5 stats       1 listing — 10 div" in lines
    assert "             4 stats       3 listings — 12 ex, 15 ex, 40 ex" in lines
    assert text.index("  market ") < text.index("  tighter ")


def test_an_exact_price_has_no_tighter_rungs_to_show():
    priced = PricedItem(
        name="Eagle Scarab", item_class=ItemClass.GEAR, price_ex=1.0,
        source="trade", tag="exact", listings=10, matches=124,
    )
    assert "tighter" not in render(ITEM, priced, RATES)


def test_the_dump_note_comes_after_the_market_row():
    """Above the row it separated the reader from the prices; the numbers are
    the answer and the note is how to read them."""
    lines = render(ITEM, _traded(skewed=True), RATES).splitlines()
    row = next(i for i, l in enumerate(lines) if l.startswith("  market "))
    note = next(i for i, l in enumerate(lines) if "read the 25th" in l)
    assert note > row


def test_an_ordinary_sample_is_not_flagged():
    text = render(ITEM, _traded(median_ex=3.0, skewed=False), RATES)
    assert "dump" not in text and "read the 25th" not in text


def test_a_divine_exchange_price_wears_the_unit_not_a_note():
    """A price read off the divine book used to carry a "priced against
    divine" line. The unit already says it — "2.67 div" IS that fact — so the
    row is dressed like the market row instead: lit, and inverted on div."""
    from sox import report

    priced = PricedItem(
        name="Khatal's Rejuvenation", item_class=ItemClass.GEM, price_ex=908.0,
        source="exchange", tag=None, offers=12, stock=340, ask_ex=908.0,
        quoted="divine", item_class_name="gem",
    )
    text = render(ITEM, priced, RATES)
    assert "priced against" not in text
    assert f"{report.MARKET_DIV}2.67 div{report.RESET}" in text


def test_an_index_price_is_lit_like_the_market_row():
    """Expansive Alloy off the exchange at 1 div lit up inverse; Protective
    Alloy off the index at 1.31 div sat plain beside it. The source is not
    the price: the index row dresses like the other two, lit, inverted
    on div."""
    from sox import report

    divine = PricedItem(
        name="Protective Alloy", item_class=ItemClass.CURRENCY, price_ex=446.2,
        source="index", tag=None, quantity=11,
    )
    assert f"  index      {report.MARKET_DIV}1.31 div{report.RESET}" in render(ITEM, divine, RATES)
    exalted = PricedItem(
        name="Protective Alloy", item_class=ItemClass.CURRENCY, price_ex=40.0,
        source="index", tag=None, quantity=11,
    )
    assert f"  index      {report.MARKET}40 ex{report.RESET}" in render(ITEM, exalted, RATES)


def test_an_exalted_exchange_price_is_lit_like_the_market_row():
    from sox import report

    priced = PricedItem(
        name="Omen", item_class=ItemClass.GEM, price_ex=1.0, source="exchange",
        tag=None, offers=1303, stock=6654, ask_ex=1.0, quoted="exalted",
    )
    text = render(ITEM, priced, RATES)
    assert "against divine" not in text
    assert f"{report.MARKET}1 ex{report.RESET}" in text
    assert report.MARKET_DIV not in text


def test_the_query_renders_under_searched_as():
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="relaxed:1", reason="score 4", score=4,
        breakdown=ROWS, listings=9, median_ex=12.5, p25_ex=12.5,
        searched_group="minion", searched_stats=("Minions deal #% increased Damage",),
        query_stats=("Minions deal #% increased Damage ≥ 20",
                     "total chaos resistance ≥ 30"),
    )
    text = render(ITEM, priced, RATES)
    as_row = text.index("searched   as minion")
    assert text.index("Minions deal #% increased Damage ≥ 20") > as_row
    assert "total chaos resistance ≥ 30" in text


def test_the_query_renders_without_an_archetype_too():
    """A twice-corrupted chest has no dominant buyer, so there is no
    "searched as" row — the query must not vanish with it."""
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="exact", reason="score 4", score=4,
        breakdown=ROWS, listings=9, median_ex=12.5, p25_ex=12.5,
        query_stats=("Grants Skill: Level 20 Spirit Vessel",
                     "Companions have #% increased maximum Life ≥ 40"),
    )
    text = render(ITEM, priced, RATES)
    assert "searched   " in text
    assert "Grants Skill: Level 20 Spirit Vessel" in text
    assert "Companions have #% increased maximum Life ≥ 40" in text


def test_sections_indent_two_spaces_searched_blue_unsearched_red():
    """Unsearched is what the price does NOT account for — the reason to
    doubt the number — so it is lit bright red, not dimmed into the margin."""
    from sox.report import BLUE, UNSEARCHED

    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="relaxed:1", reason="score 4", score=4,
        breakdown=ROWS, listings=9, median_ex=12.5, p25_ex=12.5,
        searched_group="minion", searched_stats=("x",),
        query_stats=("Minions deal #% increased Damage ≥ 20",),
        unsearched=(("+8% to Fire Resistance", "widened away"),),
    )
    body = render(ITEM, priced, RATES).splitlines()
    assert body[1].startswith("  type"), "section titles indent two spaces"
    assert any(l.startswith("  searched") for l in body)
    assert any(l.startswith("  unsearched") for l in body)
    assert f"{BLUE}Minions deal #% increased Damage ≥ 20" in "\n".join(body)
    assert UNSEARCHED == "\033[91m", "bright red"
    assert f"{UNSEARCHED}+8% to Fire Resistance" in "\n".join(body)


JUNK = PricedItem(
    name="Doom Shield", item_class=ItemClass.GEAR, price_ex=None,
    source="unpriced", tag="junk", reason="score 2", score=2,
    item_class_name="Shields", category="armour.shield",
)


def test_the_title_wears_the_games_rarity_colour():
    """In game the header IS the rarity — yellow rare, blue magic, orange
    unique, white normal — on the name and the base alike. The type row says
    the word too: colour does not grep, and a junk rare is never searched,
    so the search pin that names the rarity never printed and nothing on
    screen said a Ligurium Talisman was rare.
    """
    from sox.report import RESET, title

    body = render({**ITEM, "rarity": "Rare"}, JUNK, RATES).splitlines()
    assert body[0] == f"\033[38;2;255;255;119mDoom Shield  [Tower Shield]{RESET}"
    assert body[1] == "  type       rare · Shields → armour.shield   ilvl 70"
    # The game's hues, but bright: the tooltip's own values are painted on a
    # near-black panel, and its unique orange (175,96,37) read as brown on a
    # terminal.
    assert title({**ITEM, "rarity": "Unique"}).startswith("\033[38;2;255;140;0m")
    assert title({**ITEM, "rarity": "Magic"}).startswith("\033[38;2;160;160;255m")
    assert title({**ITEM, "rarity": "Normal"}).startswith("\033[38;2;255;255;255m")
    # A gem or a currency has no rarity; the game paints those by what they are.
    gem = {"baseType": "Uncut Skill Gem (Level 19)", "itemClass": "Uncut Skill Gems"}
    assert title(gem) == f"\033[38;2;64;224;208mUncut Skill Gem (Level 19){RESET}"
    # Nothing known about it: the title stays plain and the row says nothing.
    body = render(ITEM, JUNK, RATES).splitlines()
    assert body[0] == "Doom Shield  [Tower Shield]"
    assert body[1] == "  type       Shields → armour.shield   ilvl 70"


def test_the_watch_header_keeps_the_rarity_colour():
    """The feed's header used to be tinted by price. The rarity colour is the
    title now, so bold is all the header adds — and the timestamp before it."""
    from sox import watch
    from sox.report import RESET

    body = render({**ITEM, "rarity": "Rare"}, JUNK, RATES)
    head = watch.entry(body).splitlines()[0]
    assert head.endswith(
        f" {watch.BOLD}\033[38;2;255;255;119mDoom Shield  [Tower Shield]{RESET}{RESET}")
    assert watch.detected("x", "searching…").startswith(watch.timestamp()[:6])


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


@pytest.mark.parametrize("rarity,ilvl,needed", [
    ("Magic", 70, 4), ("Normal", 84, 4), ("Rare", 82, 4), ("Rare", 70, 6)])
def test_a_junk_verdict_names_the_score_that_item_needed(rarity, ilvl, needed):
    """A magic item is searched from 4, and the row told every one of them
    it needed 6."""
    item = {**ITEM, "rarity": rarity, "ilvl": ilvl}
    assert f"JUNK  (score 2, needs {needed})" in render(item, JUNK, RATES)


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
    from sox.report import DIM, RESET, UNSEARCHED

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
    from sox.report import DIM, RESET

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


def test_the_type_row_says_corrupted():
    """The small red word at the tooltip's foot, on the type row."""
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="exact", listings=9, median_ex=12.5, p25_ex=12.5,
        item_class_name="Shields", category="armour.shield",
    )
    text = render({**ITEM, "rarity": "Rare", "corrupted": True}, priced, RATES)
    assert "  type       rare · corrupted · Shields → armour.shield" in text
    text = render({**ITEM, "rarity": "Rare"}, priced, RATES)
    assert "corrupted" not in text


def test_an_item_priced_while_the_search_was_down_says_so():
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=None,
        source="unpriced", tag="unpriced:search-down", search_down=1700.0,
    )
    text = render(ITEM, priced, RATES)
    assert "search down" in text and "28 min" in text


def test_an_item_priced_while_the_exchange_was_down_says_so():
    priced = PricedItem(
        name="Omen", item_class=ItemClass.CURRENCY, price_ex=275.0,
        source="index", tag=None, quantity=118, exchange_down=61.0,
    )
    assert "exchange down, 1 min left — priced without it" in render(ITEM, priced, RATES)


def test_a_stone_priced_off_the_book_while_the_search_is_down_says_so():
    priced = PricedItem(
        name="Stone", item_class=ItemClass.ENDGAME, price_ex=6.0,
        source="exchange", tag="waystone", loot=(83, "juice it"), search_down=1700.0,
    )
    assert "search down, 28 min left — priced without it" in render(ITEM, priced, RATES)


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


def _list_at(**kw) -> list[str]:
    """The "list at" row and the line under it, for a rare worth 2 div."""
    fields = dict(name="Doom Shield", item_class=ItemClass.GEAR, price_ex=None,
                  source="unpriced", tag="mods-only",
                  worth=Worth(681.2, (), (), 4.0, 700, "2026-12-25"))
    body = render(ITEM, PricedItem(**{**fields, **kw}), RATES).split("\n")
    at = next(i for i, line in enumerate(body) if line.startswith("  list at"))
    return body[at:at + 2]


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
    from sox.report import _roughly

    assert [_roughly(ex, {}) for ex in (0.42, 1, 1.3, 4.2, 9.3, 42, 168, 13_700)] == [
        "0.4 ex", "1 ex", "1.5 ex", "4 ex", "10 ex", "40 ex", "150 ex", "15,000 ex"]
    assert _roughly(16.8 * 340.6, RATES) == "15 div"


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
