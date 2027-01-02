"""No source that fails may stop sox while another can still price.

Since about 2026-12-29 the trade site answers its bulk exchange with 401 to
anyone not logged in. The rates are read from it at the start, so `sox` and
`sox watch` ended there, with item searches working as before.
"""

import io
import time

import httpx
import pytest

from sox import cli, clipboard
from sox.cache import Cache
from sox.config import Config
from sox.ggg.exchange import ExchangeClient, ExchangeClosed
from sox.ggg.governor import RateGovernor
from sox.ggg.session import GGGSession
from sox.ggg.trade import TradeClient
from sox.scout import ScoutClient, Snapshot
from sox.valuation.exchange_pricer import exchange_rates

DIVINE = "Item Class: Stackable Currency\nRarity: Currency\nDivine Orb\n--------\nStack Size: 1/10"
OMEN = DIVINE.replace("Divine Orb", "Omen of Whittling")
LOGIN = (401, {"error": {"code": 8, "message": "Unauthorized"}})
IDS = {"result": [{"entries": [{"id": "divine", "text": "Divine Orb"},
                               {"id": "chaos", "text": "Chaos Orb"},
                               {"id": "omen", "text": "Omen of Whittling"}]}]}
LEAGUES = [{"Value": "Test League", "ShortName": "test", "IsCurrent": True, "DivinePrice": 300.0}]
INDEX = [("Divine Orb", 300.0), ("Chaos Orb", 15.0), ("Omen of Whittling", 77.0)]
RATES = {"exalted": 1.0, "divine": 300.0, "chaos": 15.0}


class Site:
    """Both sites; `answers` maps a part of the path to (status, json) or an error."""

    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def __call__(self, request):
        path = request.url.path
        self.asked.append(path)
        for part, answer in self.answers.items():
            if f"/{part}" in path:
                if isinstance(answer, Exception):
                    raise answer
                return httpx.Response(answer[0], json=answer[1])
        if path.endswith("/data/static"):
            return httpx.Response(200, json=IDS)
        if path.endswith("/Leagues"):
            return httpx.Response(200, json=LEAGUES)
        if path.endswith("/ByCategory"):
            first = request.url.params["category"] == "currency"
            return httpx.Response(200, json={"Pages": 1, "Items": [
                {"Text": name, "CurrentPrice": price, "CurrentQuantity": 50}
                for name, price in INDEX if first]})
        return httpx.Response(200, json={"result": []})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))

    def session(self):
        return GGGSession(lambda name: RateGovernor(name=name), self.client(), "sox-test")

    def books(self):
        return sum("/exchange/" in path for path in self.asked)


@pytest.fixture
def cache(tmp_path):
    return Cache(tmp_path / "c.sqlite")


@pytest.mark.parametrize("answer, said, wait", [
    (LOGIN, "login", 3600), (httpx.ReadTimeout("slow"), "ReadTimeout", 300),
    ((502, {}), "GGGError", 300)])
def test_a_closed_exchange_is_asked_again_only_later(cache, answer, said, wait):
    site, now = Site(exchange=answer), [0.0]
    exchange = ExchangeClient(site.session(), cache, "Test", clock=lambda: now[0])
    for now[0] in (0.0, wait - 1.0):
        with pytest.raises(ExchangeClosed, match=said):
            exchange.book("divine")
    assert site.books() == 1
    now[0], site.answers = wait + 1.0, {}
    exchange.book("divine")
    assert site.books() == 2 and exchange.closed == ""


@pytest.mark.parametrize("fills, divine", [
    ({"Divine Orb": (350.0, 1e8)}, 350.0),      # older than a fill may be, still the best left
    ({"Divine Orb": (900.0, 10.0)}, 300.0),     # hardly traded: no price
    ({}, 300.0)])
def test_the_rates_come_from_the_games_own_trades_then(cache, fills, divine):
    exchange = ExchangeClient(Site(exchange=LOGIN).session(), cache, "Test")
    old = Snapshot(fills, epoch=time.time() - 10 * 3600)
    assert exchange_rates(exchange, RATES, fills=old) == RATES | {"divine": divine}


@pytest.fixture
def run(monkeypatch, tmp_path):
    """A whole command against `site`, with fills ten hours old in the cache."""
    def go(site, command, *items):
        path = tmp_path / "cache.sqlite"
        before = Cache(path)
        before.put("exchange_fills", "test", {
            "epoch": time.time() - 10 * 3600, "fills": {"Divine Orb": [350.0, 1e8]}}, ttl=3600)
        before.close()
        monkeypatch.setattr(cli, "http_client", site.client)
        monkeypatch.setattr(cli, "load_config", lambda _path: Config(cache_path=path))
        monkeypatch.setattr(cli.sys, "stdin", io.StringIO("\n\n".join(items)))
        monkeypatch.setattr(clipboard, "listen", lambda _poll: iter(items))
        monkeypatch.setattr(clipboard, "describe_backend", lambda: "test")
        return cli.main([command])
    return go


@pytest.mark.parametrize("command", ["price", "watch"])
@pytest.mark.parametrize("answer, said", [(LOGIN, "wants a login"),
                                          (httpx.ConnectError("no route"), "did not answer")])
def test_a_closed_exchange_does_not_stop_sox(run, capsys, command, answer, said):
    site = Site(exchange=answer, SnapshotPairs=(500, {}))
    assert run(site, command, DIVINE, OMEN) == 0
    heard = capsys.readouterr()
    everything = heard.out + heard.err
    assert everything.count("!! exchange closed") == 1 and said in everything
    assert "error" not in heard.err.replace("ConnectError", "")
    omen = heard.out.split("Omen of Whittling")[-1]
    assert "77 ex" in omen and "exchange closed" in omen and "priced without it" in omen
    assert site.books() == 1


def test_a_tier_whose_book_cannot_be_read_is_not_called_untraded(run, capsys):
    ids = {"result": [{"entries": [{"id": "waystone-12", "text": "Waystone (Tier 12)"}]}]}
    stone = ("Item Class: Waystones\nRarity: Normal\nWaystone (Tier 12)\n--------\n"
             "Waystone Tier: 12\n--------\nItem Level: 76\n")
    for answer, untraded in [(LOGIN, False), ((200, {"result": {}}), True)]:
        assert run(Site(exchange=answer, data=(200, ids)), "price", stone) == 0
        out = capsys.readouterr().out
        assert "not priced" in out and ("nobody trades" in out) is untraded
        assert ("its book was not read" in out) is not untraded


@pytest.mark.parametrize("command", ["price", "watch"])
@pytest.mark.parametrize("answer", [httpx.ConnectError("no route"), (503, {})])
def test_the_last_answers_stand_in_when_nothing_is_up(run, capsys, monkeypatch, command, answer):
    assert run(Site(), "price", OMEN) == 0
    later = time.time() + 30 * 86400        # every stored answer is past its time
    monkeypatch.setattr(Cache.__init__, "__defaults__", (lambda: later,))
    capsys.readouterr()
    site = Site(**{part: answer for part in ("Leagues", "data", "exchange")})
    assert run(site, command, OMEN) == 0
    assert "77 ex" in capsys.readouterr().out
    assert {"/poe2/Leagues", "/api/trade2/data/static"} <= set(site.asked)


def test_without_the_list_of_mods_the_best_known_are_still_searched(cache, capsys):
    trade = TradeClient(Site(data=(503, {})).session(), cache, "Test")
    listed = cli.load_mods()
    assert cli._mod_index(listed, trade) == cli._mod_index(listed, None)
    assert "only the best known" in capsys.readouterr().err


def test_a_first_run_with_the_index_down_says_so(cache):
    index = ScoutClient(Site(Leagues=(503, {})).client(), cache, "sox-test")
    with pytest.raises(httpx.HTTPError):
        index.league()
