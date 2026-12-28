"""Answers from the index that are short, odd or missing.

Every endpoint used here is undocumented, so any field can go. What must not
happen is a price read off the wrong pair, or an empty answer kept for an hour.
"""

import httpx
import pytest

from sox.cache import Cache
from sox.scout import STALE_SNAPSHOT_S, IndexEntry, ScoutClient, Snapshot, is_hardcore

LEAGUES = [
    {"Value": "HC Conquerors", "ShortName": "conquerorshc", "IsCurrent": True,
     "DivinePrice": 500.0},
    {"Value": "Standard", "ShortName": "standard", "IsCurrent": False},
    {"Value": "Conquerors", "ShortName": "conquerors", "IsCurrent": True,
     "DivinePrice": None, "BaseCurrencyText": "Exalted Orb"},
]


def build(tmp_path, routes, now=None):
    """A client answering `routes`, last path part -> payload or status code."""
    asked = []

    def handler(request):
        part = request.url.path.split("/")[-1]
        asked.append(part)
        answer = routes.get(part, 404)
        return (httpx.Response(answer) if isinstance(answer, int)
                else httpx.Response(200, json=answer))

    clock = {} if now is None else {"clock": lambda: now[0]}
    scout = ScoutClient(httpx.Client(transport=httpx.MockTransport(handler)),
                        Cache(tmp_path / "c.sqlite", **clock), "sox-test")
    return scout, asked


def side(name, price, traded):
    return name and {"Text": name}, {"RelativePrice": price, "ValueTraded": traded}


def pair(one, two):
    (a, a_data), (b, b_data) = side(*one), side(*two)
    return {"CurrencyOne": a, "CurrencyOneData": a_data,
            "CurrencyTwo": b, "CurrencyTwoData": b_data}


EXALTED = ("Exalted Orb", 0.5, 1000)


@pytest.mark.parametrize("entry, hardcore", [
    ({"Value": "HC Conquerors"}, True), ({"Value": "Hardcore"}, True),
    ({"Value": "X", "ShortName": "XHC"}, True), ({"Value": "Conquerors"}, False),
    ({}, False), ({"Value": None, "ShortName": None}, False),
])
def test_a_hardcore_league_is_known_by_any_of_its_three_marks(entry, hardcore):
    assert is_hardcore(entry) is hardcore


def test_the_current_league_is_the_one_on_the_side_asked_for(tmp_path):
    scout, _ = build(tmp_path, {"Leagues": LEAGUES})
    soft, hard = scout.current_league(), scout.current_league(hardcore=True)
    assert (soft.value, soft.short, soft.divine_price_ex) == ("Conquerors", "conquerors", 0.0)
    assert (hard.value, hard.divine_price_ex) == ("HC Conquerors", 500.0)
    assert hard.base_currency == "Exalted Orb", "assumed when the index leaves it out"


@pytest.mark.parametrize("hardcore, side_named", [(False, "softcore"), (True, "hardcore")])
def test_no_league_in_play_names_the_side_that_was_asked_for(tmp_path, hardcore, side_named):
    scout, _ = build(tmp_path, {"Leagues": LEAGUES[1:2]})
    with pytest.raises(RuntimeError, match=f"no current {side_named} league"):
        scout.current_league(hardcore=hardcore)


def test_a_category_answer_without_a_page_count_or_a_quantity(tmp_path):
    scout, asked = build(tmp_path, {
        "ByCategory": {"Items": [{"Name": "Mageblood", "CurrentPrice": 9.0}]}})
    entry = scout.prices("conquerors")["Mageblood"]
    assert entry == IndexEntry("Mageblood", 9.0, 0, {})
    assert len(asked) == 24, "one page a category, not a second one of the same"


def test_a_currency_is_priced_off_the_pair_it_traded_most_in(tmp_path):
    """In either order: the thin pair is the one a single trade can move."""
    deep, thin = ("Divine Orb", 180.0, 5000), ("Divine Orb", 20.0, 10)
    for n, pairs in enumerate(([deep, thin], [thin, deep])):
        (tmp_path / str(n)).mkdir()
        scout, _ = build(tmp_path / str(n), {
            "SnapshotPairs": [pair(EXALTED, side_) for side_ in pairs],
            "ExchangeSnapshot": {"Epoch": 1000}})
        snapshot = scout.exchange_fills("conquerors")
        assert snapshot["Divine Orb"] == (360.0, 10_000.0)
        assert snapshot["Exalted Orb"][0] == 1.0
        assert snapshot.epoch == 1000.0


def test_a_side_without_a_name_or_a_price_is_passed_over(tmp_path):
    scout, _ = build(tmp_path, {"SnapshotPairs": [
        pair(EXALTED, ("Chaos Orb", 0, 900)),
        pair((None, 4.0, 900), ("Vaal Orb", 2.0, None)),
    ]})
    snapshot = scout.exchange_fills("conquerors")
    assert snapshot.fills == {"Exalted Orb": (1.0, 2000.0), "Vaal Orb": (4.0, 0.0)}


@pytest.mark.parametrize("pairs", [
    500, [], None, [pair(("Divine Orb", 180.0, 5000), ("Chaos Orb", 9.0, 100))],
])
def test_no_answer_to_price_by_is_empty_and_asked_for_again(tmp_path, pairs):
    """Without exalted's own figure nothing can be put in exalted. Kept, the
    empty answer would stand for the hour."""
    scout, asked = build(tmp_path, {"SnapshotPairs": pairs})
    for _ in range(2):
        snapshot = scout.exchange_fills("conquerors")
        assert not snapshot and snapshot.age() is None
        assert snapshot.get("Divine Orb") is None
    assert asked.count("SnapshotPairs") == 2


@pytest.mark.parametrize("answer, epoch", [
    ({"Epoch": 1000}, 1000.0), ({"Epoch": None}, None), ({}, None), ([1000], None), (500, None),
])
def test_losing_the_snapshot_time_does_not_lose_the_prices(tmp_path, answer, epoch):
    scout, _ = build(tmp_path, {
        "SnapshotPairs": [pair(EXALTED, ("Divine Orb", 180.0, 5000))],
        "ExchangeSnapshot": answer})
    snapshot = scout.exchange_fills("conquerors")
    assert snapshot["Divine Orb"][0] == 360.0
    assert snapshot.epoch == epoch


def test_the_fills_are_asked_for_once_an_hour_unless_refreshed(tmp_path):
    now = [10_000.0]
    scout, asked = build(tmp_path, {
        "SnapshotPairs": [pair(EXALTED, ("Divine Orb", 180.0, 5000))],
        "ExchangeSnapshot": {"Epoch": 9000}}, now)
    first = scout.exchange_fills("conquerors")
    now[0] += 3599
    assert scout.exchange_fills("conquerors") == first, "and the age rides along"
    assert asked.count("SnapshotPairs") == 1
    scout.exchange_fills("conquerors", refresh=True)
    assert asked.count("SnapshotPairs") == 2
    now[0] += 3601
    scout.exchange_fills("conquerors")
    assert asked.count("SnapshotPairs") == 3


def test_a_snapshot_cached_before_it_carried_its_time_still_reads(tmp_path):
    scout, asked = build(tmp_path, {})
    assert not scout.cached_fills("conquerors"), "nothing was ever cached"
    scout._cache.put("exchange_fills", "conquerors", {"Divine Orb": [360.0, 9.0]}, ttl=60)
    snapshot = scout.cached_fills("conquerors")
    assert snapshot["Divine Orb"] == (360.0, 9.0)
    assert snapshot.age() is None
    assert asked == []


def test_a_snapshot_is_never_younger_than_now():
    """Their clock and ours differ; a minus age would read as fresh forever."""
    snapshot = Snapshot({"Divine Orb": (360.0, 1.0)}, epoch=1000.0)
    assert snapshot.age(now=990.0) == 0.0
    assert snapshot.age(now=1060.0) == 60.0


def test_a_snapshot_is_stale_after_three_hours():
    assert STALE_SNAPSHOT_S == 10_800
