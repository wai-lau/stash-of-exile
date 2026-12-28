"""A cut gem the index lacks is searched: by name, level and quality.

Styrn's Ferocity — a Lineage support gem, an endgame-only drop — came back
"unpriced:no-category:Support Gems". Gems were filed as "the index prices
these" and the trade category table carried no gem row, so a gem the index
had never seen had nowhere to be searched. The trade API files them under
gem.activegem / gem.supportgem / gem.metagem, with a gem_level floor.

A gem is one good at one level: its lines are its effect, not affixes, so
none of them is a stat filter; and its requirements follow its level, so a
requirement cap would only exclude the higher-level copies the level floor
lets in.
"""

from pathlib import Path

from sox import itemtext
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_notables, load_uniques
from sox.valuation.classify import ItemClass, classify
from sox.valuation.mods import build_index
from sox.valuation.categories import category_for
from sox.valuation.query import build_query, explain_query
from sox.valuation.stat_filters import searchable_mods

MODS = build_index(load_mods())
BASES, UNIQUES, NOTABLES = load_bases(), load_uniques(), load_notables()
FIXTURES = Path(__file__).parent / "fixtures" / "items"


def gem():
    return itemtext.parse((FIXTURES / "LineageSupportGem.txt").read_text())


def gem_of(item_class: str, name: str, level: int = 12) -> dict:
    return itemtext.parse(
        f"Item Class: {item_class}\nRarity: Gem\n{name}\n--------\n"
        f"Attack\nLevel: {level}\n--------\nRequires: Level 40, 80 Dex\n"
        "--------\nDoes a thing.\n"
    )


def test_every_cut_gem_class_has_a_trade_category():
    assert category_for(gem()) == "gem.supportgem"
    assert category_for(gem_of("Skill Gems", "Lightning Arrow")) == "gem.activegem"
    assert category_for(gem_of("Meta Gems", "Mirage Archer")) == "gem.metagem"


def test_a_gem_the_index_lacks_is_searched_not_left_unpriced():
    from sox.pricing import wants_search

    item = gem()
    assert classify(item) is ItemClass.GEM
    verdict = candidates.assess(item, None, MODS, BASES, UNIQUES)
    assert wants_search(verdict, None, item), "no index price and a category: search it"


def test_the_gem_search_asks_for_this_gem_at_its_level_and_quality():
    query = build_query(gem(), category_for(gem()), MODS, NOTABLES)["query"]
    assert query["type"] == "Styrn's Ferocity"
    assert query["filters"]["type_filters"]["filters"]["category"] == {"option": "gem.supportgem"}
    assert query["filters"]["type_filters"]["filters"]["quality"] == {"min": 7}
    assert query["filters"]["misc_filters"]["filters"]["gem_level"] == {"min": 1}
    # A clean gem still prices against clean copies.
    assert query["filters"]["misc_filters"]["filters"]["corrupted"] == {"option": "false"}


def test_a_gem_s_lines_are_its_effect_not_stat_filters():
    item = gem()
    assert item["explicitMods"], "the clipboard does carry the effect lines"
    assert searchable_mods(item) == []
    query = build_query(item, category_for(item), MODS, NOTABLES)["query"]
    assert query["stats"] == [{"type": "and", "filters": []}]


def test_a_gem_s_requirements_are_not_a_cap():
    item = gem_of("Skill Gems", "Lightning Arrow", level=12)
    assert item["requirements"] == {"lvl": 40, "dex": 80}
    query = build_query(item, category_for(item), MODS, NOTABLES)["query"]
    assert "req_filters" not in query["filters"]
    assert query["filters"]["misc_filters"]["filters"]["gem_level"] == {"min": 12}


def test_the_query_lines_state_the_gem_level():
    lines = explain_query(gem(), MODS, NOTABLES)
    assert "gem level ≥ 1" in lines
    assert "quality ≥ 7%" in lines


def test_a_gem_s_lines_are_not_reported_as_unsearchable():
    # Three red rows saying the price rests on nothing, when a gem is
    # searched by name and level and its lines are never filters — the
    # same reasoning that keeps a waystone's difficulty mods off the list.
    assert candidates.unsearched_rows(gem(), MODS, NOTABLES) == []


def test_a_gem_has_no_score_breakdown_and_so_no_coherence_line():
    # assess() never scores a gem, yet its effect lines were tallied as
    # unmatched mods, and the report closed with "coherence none — the mods
    # serve different builds" about a gem that has no mods.
    assert candidates.score_rows(gem(), MODS, BASES) == []


def test_a_gem_the_index_lacks_is_priced_by_search_end_to_end(tmp_path):
    """The wiring: no exchange id, no index entry, and the gem is searched
    for by name rather than tagged unpriced:no-category."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item
    from sox.ggg.trade import Listing

    sent = []

    class OneRung:
        def search(self, query):
            sent.append(query)
            return "q1", [f"h{i}" for i in range(12)], 12

        def fetch(self, query_id, hashes):
            return [Listing(amount=30.0, currency="exalted", account="a")
                    for _ in hashes]

    class EmptyExchange:
        def ids(self):
            return {}

    priced = price_item(
        gem(), {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, OneRung(),
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
        exchange=EmptyExchange(),
    )
    assert priced.source == "trade" and priced.tag == "exact"
    assert priced.category == "gem.supportgem"
    assert priced.price_ex == 30.0
    assert sent[0]["query"]["type"] == "Styrn's Ferocity"
    assert priced.unsearched == () and priced.breakdown == ()
