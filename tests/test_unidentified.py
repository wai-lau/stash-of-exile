"""An item nobody has identified is priced against other unidentified copies.

Its mods are not known, so the base, the tier behind the word and the item
level are all there is to ask about.
"""

import types

import pytest

from sox import cli, itemtext, pricing, report
from sox.cache import Cache
from sox.ggg.session import SearchDown
from sox.ggg.trade import Listing
from sox.valuation.exchange_pricer import BulkPrice

RATES = {"exalted": 1.0, "divine": 320.0, "aug": 0.001}
BOOK = BulkPrice(7.0, 40, 900, 8.0, 6.0, "divine", 55.0)


def copied(item_class="Rings", rarity="Rare", base="Emerald Ring", word="Unidentified (Tier 5)",
           level=81, *extra):
    return "\n--------\n".join([
        f"Item Class: {item_class}\nRarity: {rarity}\n{base}",
        f"Item Level: {level}", word, *extra])


STONE = ("Waystones", "Rare", "Waystone (Tier {})", "Unidentified", 80)


def stone(tier):
    return copied(*(part.format(tier) if isinstance(part, str) else part for part in STONE))


class Site:
    """Answers each search with the next `(prices, matches)`, or raises it."""

    def __init__(self, *answers, down=0.0):
        self.answers, self.asked, self._down = list(answers), [], down

    def down(self):
        return self._down

    def search(self, query):
        self.asked.append(query["query"])
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        self.prices, total = answer
        return "q", [str(i) for i in range(len(self.prices))], total

    def fetch(self, _query_id, hashes):
        return [Listing(amount=amount, currency=currency, account="a")
                for amount, currency in self.prices[:len(hashes)]]


def ex(*prices, total=None):
    return [(p, "exalted") for p in prices], total or len(prices)


@pytest.fixture
def price(tmp_path, monkeypatch):
    def run(text, site, book=None):
        monkeypatch.setattr(pricing, "price_by_exchange", lambda *_a, **_k: book)
        item = itemtext.parse(text)
        priced = pricing.price_item(
            item, {}, RATES, cli.build_index(cli.load_mods()), cli.load_bases(),
            cli.load_uniques(), cli.load_notables(), site, Cache(tmp_path / "c.sqlite"),
            types.SimpleNamespace(status="securable", max_searches=6, force=False),
            types.SimpleNamespace(ids=dict))
        return priced, report.render(item, priced, RATES)
    return run


def test_it_is_asked_for_by_base_tier_and_level_among_the_unidentified(price):
    site = Site(ex(72.0, 90.0, 95.0))
    priced, text = price(copied(), site)
    [asked] = site.asked
    assert asked["type"] == "Emerald Ring"
    assert asked["stats"] == [{"type": "and", "filters": []}]
    assert asked["filters"] == {
        "type_filters": {"filters": {"category": {"option": "accessory.ring"},
                                     "rarity": {"option": "rare"}, "ilvl": {"min": 81}}},
        "misc_filters": {"filters": {
            "identified": {"option": "false"}, "unidentified_tier": {"min": 5},
            "corrupted": {"option": "false"}, "sanctified": {"option": "false"}}}}
    assert (priced.price_ex, priced.source, priced.searches_used) == (72.0, "trade", 1)
    assert "rare · unidentified (tier 5) · Rings" in text
    for line in ("rare · Emerald Ring", "unidentified, tier ≥ 5", "item level ≥ 81"):
        assert line in text
    assert "only 3 comparable listings" in text and "not traded" not in text


def test_a_few_of_its_tier_are_not_widened_into_any_tier(price):
    """Four tier 5 rings asked 72 to 90 ex while any tier starts at an orb of
    augmentation: the wider search is the bigger sample and the wrong price."""
    site = Site(ex(72.0, 90.0, 90.0, 90.0), ex(*[0.01] * 10, total=900))
    assert price(copied(), site)[0].price_ex == 72.0
    assert len(site.asked) == 1


def test_the_level_is_given_up_before_the_tier(price):
    site = Site(ex(), ex(), ex(4.0, 5.0, 6.0))
    priced, text = price(copied(), site)
    levels = ["ilvl" in q["filters"]["type_filters"]["filters"] for q in site.asked]
    tiers = ["unidentified_tier" in q["filters"]["misc_filters"]["filters"] for q in site.asked]
    assert (levels, tiers) == ([True, False, False], [True, True, False])
    assert all(q["type"] == "Emerald Ring" for q in site.asked)
    assert priced.price_ex == 4.0 and "read the price as a floor" in text
    assert "same item level  0 listings" in text and "any item level   0 listings" in text


def test_a_lone_listing_is_widened_past_and_still_shown(price):
    priced, text = price(copied(), Site(ex(500.0), ex(40.0, 50.0, 60.0)))
    assert priced.price_ex == 40.0
    assert "same item level  1 listing — 1.56 div" in text


@pytest.mark.parametrize("rarity, item_class, base", [
    ("Rare", "Rings", "Emerald Ring"), ("Magic", "Rings", "Emerald Ring"),
    ("Unique", "Belts", "Heavy Belt"),
])
def test_nobody_listing_it_is_said(price, rarity, item_class, base):
    site = Site(ex(), ex())
    priced, text = price(copied(item_class, rarity, base, "Unidentified"), site)
    assert len(site.asked) == 2, "with no tier the last rung asks nothing new"
    assert site.asked[0]["filters"]["type_filters"]["filters"]["rarity"] == {
        "option": rarity.lower()}
    assert "name" not in site.asked[0]
    assert priced.price_ex is None
    assert "item level ≥" not in text, "the widest question is the one that came up empty"
    assert "price      not traded unidentified" in text and "JUNK" not in text


def test_a_lockout_or_no_search_is_not_told_as_untraded(price):
    for site, said in ((Site(SearchDown(300.0)), "search down, 5 min left"),
                       (Site(down=300.0), "search down, 5 min left"),
                       (None, "not searched — identify it first")):
        priced, text = price(copied(), site)
        assert priced.price_ex is None and said in text and "not traded" not in text


def test_a_corrupted_one_is_compared_with_every_copy(price):
    site = Site(ex(1.0, 2.0, 3.0))
    price(copied("Rings", "Rare", "Emerald Ring", "Unidentified", 81, "Corrupted"), site)
    assert site.asked[0]["filters"]["misc_filters"]["filters"] == {
        "identified": {"option": "false"}}


def test_a_waystone_is_asked_for_by_its_own_tier(price):
    site = Site(ex(*[2.0] * 10, total=9592))
    priced, _ = price(stone(15), site, BOOK)
    [asked] = site.asked
    assert asked["filters"]["map_filters"] == {"filters": {"map_tier": {"min": 15}}}
    assert "type" not in asked and "ilvl" not in asked["filters"]["type_filters"]["filters"]
    assert (priced.price_ex, priced.source) == (2.0, "trade")


@pytest.mark.parametrize("tier, site, source", [
    (15, Site(ex()), "exchange"), (16, Site(ex()), "unpriced"),
    (15, Site(SearchDown(300.0)), "exchange"),
])
def test_a_waystone_nobody_lists_falls_back_on_a_book_that_is_not_bait(price, tier, site, source):
    priced, text = price(stone(tier), site, BOOK)
    assert priced.source == source
    assert ("not traded unidentified" in text) == (source == "unpriced")
    assert len(site.asked) == 1


def test_an_augmentation_is_a_price(price):
    """Rounded to nought it read as no price at all."""
    site = Site(([(1, "aug")] * 9 + [(1, "exalted")], 40))
    priced, text = price(copied(word="Unidentified"), site)
    assert priced.price_ex == 0.001 and priced.source == "trade"
    assert "low \033[1;33m<0.01 ex" in text


def test_an_identified_item_is_not_asked_for_among_the_unidentified(price):
    site = Site(ex(*[3.0] * 10))
    price(copied(word="+30% to Fire Resistance"), site)
    assert "identified" not in site.asked[0]["filters"]["misc_filters"]["filters"]
