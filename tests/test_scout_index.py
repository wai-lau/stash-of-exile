"""The index as it is read off poe2scout: every page, every category, both names.

A page or a category left out does not fail. Its items simply come back as
"no index", which looks the same as an item nobody has priced.
"""

import httpx
import pytest

from sox.cache import Cache
from sox.scout import (
    CURRENCY_CATEGORIES,
    UNIQUE_CATEGORIES,
    IndexEntry,
    ScoutClient,
    describe_age,
)


def build(tmp_path, pages):
    """A client whose index holds `pages`: category -> list of pages."""
    asked = []

    def handler(request):
        category = request.url.params["category"]
        page = int(request.url.params["page"])
        asked.append((request.url.path.split("/")[-2], category, page))
        held = pages.get(category, [[]])
        return httpx.Response(200, json={"Items": held[page - 1], "Pages": len(held)})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return ScoutClient(client, Cache(tmp_path / "c.db"), "sox-test"), asked


def item(name, price=1.0, text=None, **more):
    return {"Name": name, "Text": text, "CurrentPrice": price, **more}


def test_every_page_of_a_category_is_read(tmp_path):
    scout, asked = build(tmp_path, {
        "armour": [[item("First")], [item("Second")], [item("Third")]]})
    assert set(scout.prices("conquerors")) == {"First", "Second", "Third"}
    assert [page for _, category, page in asked if category == "armour"] == [1, 2, 3]


def test_every_category_is_asked_for_on_its_own_side(tmp_path):
    scout, asked = build(tmp_path, {})
    assert scout.prices("conquerors") == {}
    assert [(kind, category) for kind, category, _ in asked] == (
        [("Currencies", c) for c in CURRENCY_CATEGORIES]
        + [("Uniques", c) for c in UNIQUE_CATEGORIES])


def test_an_empty_page_ends_the_category_whatever_the_page_count_says(tmp_path):
    scout, asked = build(tmp_path, {"armour": [[item("First")], [], [item("Never")]]})
    assert set(scout.prices("conquerors")) == {"First"}
    assert ("Uniques", "armour", 3) not in asked


def test_an_item_is_found_by_either_of_its_names(tmp_path):
    scout, _ = build(tmp_path, {"accessory": [[
        item("Mageblood", 900.0, "Mageblood Utility Belt", CurrentQuantity=12,
             ItemMetadata={"icon": "x"})]]})
    index = scout.prices("conquerors")
    wanted = IndexEntry("Mageblood", 900.0, 12, {"icon": "x"})
    assert index == {"Mageblood": wanted, "Mageblood Utility Belt": wanted}


def test_the_long_name_tells_the_levels_of_a_gem_apart(tmp_path):
    scout, _ = build(tmp_path, {"uncutgems": [[
        item("Uncut Skill Gem", 8.0, "Uncut Skill Gem (Level 20)"),
        item("Uncut Skill Gem", 1.0, "Uncut Skill Gem (Level 4)")]]})
    index = scout.prices("conquerors")
    assert index["Uncut Skill Gem (Level 20)"].price_ex == 8.0
    assert index["Uncut Skill Gem (Level 4)"].price_ex == 1.0
    assert index["Uncut Skill Gem"].price_ex == 8.0, "the first one listed keeps it"


def test_an_item_without_a_price_or_a_name_is_left_out(tmp_path):
    scout, _ = build(tmp_path, {"currency": [[
        item("Unpriced", None), item(None, 3.0), item("Free", 0.0)]]})
    assert set(scout.prices("conquerors")) == {"Free"}


def test_the_index_is_read_once_and_comes_back_the_same(tmp_path):
    scout, asked = build(tmp_path, {"currency": [[
        item("Divine Orb", 325.0, CurrentQuantity=40)]]})
    first = scout.prices("conquerors")
    requests = len(asked)
    assert scout.prices("conquerors") == first
    assert len(asked) == requests
    scout.prices("standard")
    assert len(asked) == 2 * requests, "one league's prices answered for another"


def test_the_rates_follow_the_index_and_skip_what_it_lacks(tmp_path):
    scout, _ = build(tmp_path, {})
    rates = scout.currency_rates({"Divine Orb": IndexEntry("Divine Orb", 325.0, 1, {})})
    assert rates == {"exalted": 1.0, "divine": 325.0}


@pytest.mark.parametrize("seconds, said", [
    (59, "0min"), (3599, "59min"), (3600, "1h"),
    (48 * 3600 - 1, "47h"), (48 * 3600, "2d"),
])
def test_an_age_is_said_in_its_own_unit(seconds, said):
    assert describe_age(seconds) == said
