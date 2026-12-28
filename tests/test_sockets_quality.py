"""Sockets and quality are part of the good, and the search must say so.

An Exceptional Shrouded Mail — a normal craft base carrying rune sockets
and over-baseline quality — priced at the 1 ex junk floor of 1,461
listings because the search asked for its base, level and defences and
nothing else: a bare 0-socket copy counted as a comparable.

Two floors fix it. The socket count is a minimum like every defence — a
listing with fewer sockets is a worse item, whatever else it shows. And
quality is floored only ABOVE the 20% baseline: a whetstone takes any
listing to 20, so under it the cheaper copy is still a comparable, while
past it the quality cannot be bought and is the good itself — the trade
filters even file defences normalised to 20%, so without this floor the
extra quality is priced at exactly nothing.
"""

from pathlib import Path

from sox import itemtext
from sox.report import PricedItem, render
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.classify import ItemClass
from sox.valuation.mods import build_index
from sox.valuation.properties import socket_count
from sox.valuation.categories import category_for
from sox.valuation.query import build_query, explain_query

MODS = build_index(load_mods())
NOTABLES = load_notables()
FIXTURES = Path(__file__).parent / "fixtures" / "items"


def parsed(name):
    return itemtext.parse((FIXTURES / name).read_text())


def query_for(item):
    return build_query(item, category_for(item), MODS, NOTABLES)["query"]


def test_rune_sockets_are_counted_and_gem_sockets_are_not():
    # "Sockets: S S S" is three rune sockets; a meta gem's "G G G G" holds
    # skill gems, which the rune_sockets filter does not count.
    assert socket_count(parsed("ArmourHighValueRareItem.txt")) == 3
    assert socket_count(parsed("ForgottenWardenTwiceCorrupted.txt")) == 2
    assert socket_count(parsed("MetaSkillGem.txt")) == 0
    assert socket_count(parsed("NormalItem.txt")) == 0


def test_the_search_floors_the_socket_count():
    query = query_for(parsed("ArmourHighValueRareItem.txt"))
    filters = query["filters"]["equipment_filters"]["filters"]
    assert filters["rune_sockets"] == {"min": 3}


def test_an_item_with_no_sockets_sends_no_socket_filter():
    query = query_for(parsed("NormalItem.txt"))
    filters = query["filters"]["equipment_filters"]["filters"]
    assert "rune_sockets" not in filters


def test_quality_above_the_baseline_is_floored():
    query = query_for(parsed("FracturedItem.txt"))  # Quality: +25%
    assert query["filters"]["type_filters"]["filters"]["quality"] == {"min": 25}


def test_quality_a_whetstone_can_reach_is_not_floored():
    query = query_for(parsed("ArmourHighValueRareItem.txt"))  # Quality: +20%
    assert "quality" not in query["filters"]["type_filters"]["filters"]


def test_a_unique_s_over_baseline_quality_is_floored():
    query = query_for(parsed("ForgottenWardenTwiceCorrupted.txt"))  # +27%
    assert query["filters"]["type_filters"]["filters"]["quality"] == {"min": 27}


def test_the_query_lines_state_both_floors():
    lines = explain_query(parsed("FracturedItem.txt"), MODS, NOTABLES)
    assert "rune sockets ≥ 2" in lines
    assert "quality ≥ 25%" in lines


def test_the_type_row_shows_quality_and_sockets():
    item = parsed("FracturedItem.txt")
    priced = PricedItem(
        name="Miracle Siege", item_class=ItemClass.GEAR, price_ex=12.5,
        source="trade", tag="exact", listings=3, item_class_name="Bows",
        category="weapon.bow",
    )
    type_row = render(item, priced, {"exalted": 1.0}).splitlines()[1]
    assert "quality +25%" in type_row
    assert "sockets 2" in type_row


def test_the_type_row_stays_bare_without_either():
    priced = PricedItem(
        name="Doom Shield", item_class=ItemClass.GEAR, price_ex=None,
        source="unpriced", tag="junk",
    )
    item = {"name": "Doom Shield", "baseType": "Tower Shield", "ilvl": 70}
    type_row = render(item, priced, {"exalted": 1.0}).splitlines()[1]
    assert "quality" not in type_row
    assert "sockets" not in type_row


def test_the_query_lines_state_the_dps_floor():
    """"was the dps searched?" — it was, rune-free, and nothing in the
    output said so: a spear's searched list showed the socket and quality
    floors and stopped, with the damage mods folded into a filter the
    report never named."""
    from sox.valuation.damage import LOCAL_DAMAGE_MODS
    from sox.valuation.stat_filters import searchable_mods

    item = parsed("HighDamageRareItem.txt")
    lines = explain_query(item, MODS, NOTABLES)
    dps = [line for line in lines if line.startswith("dps ≥ 1272.3")]
    assert len(dps) == 1, lines
    feeders = [t for t in searchable_mods(item)
               if any(p.search(t) for p in LOCAL_DAMAGE_MODS)]
    assert feeders, "the fixture carries local damage mods"
    for text in feeders:
        assert text in dps[0]
