"""The commands as they are typed, from the item text to the printed price.

The pricing itself is tested piece by piece elsewhere. What was not tested is
the part around it: which text counts as an item, what a run exits with, and
that one item the network fails on does not end a session of many.
"""

import io
import types
from pathlib import Path

import httpx
import pytest

from sox import cli, clipboard, pricing
from sox.config import load_config
from sox.scout import IndexEntry, Snapshot
from sox.valuation.rolls import roll_percentiles

FIXTURES = Path(__file__).parent / "fixtures" / "items"
LEAGUE = types.SimpleNamespace(value="Runes of Aldur", short="runes",
                               divine_price_ex=320.0)
DIVINE = "Item Class: Stackable Currency\nRarity: Currency\nDivine Orb\n--------\nStack Size: 1/10"
CHAOS = DIVINE.replace("Divine", "Chaos")


class Scout:
    """The index with two currencies in it."""

    current = ("Runes of Aldur",)

    def __init__(self, *_args):
        pass

    def league(self, name, hardcore=False):
        return LEAGUE

    def current_leagues(self, hardcore=False):
        return self.current

    def prices(self, _league):
        return {"Divine Orb": IndexEntry("Divine Orb", 320.0, 900, {}),
                "Chaos Orb": IndexEntry("Chaos Orb", 17.0, 900, {})}

    def currency_rates(self, _index):
        return {"exalted": 1.0, "divine": 320.0}


@pytest.fixture
def closed(monkeypatch, tmp_path):
    """The commands cut off from the network and the real config; the list
    fills when the cache is closed."""
    shut = []
    monkeypatch.setattr(cli, "ScoutClient", Scout)
    monkeypatch.setattr(cli, "Cache", lambda _path: types.SimpleNamespace(
        close=lambda: shut.append(True)))
    monkeypatch.setattr(cli, "load_config",
                        lambda _path: load_config(tmp_path / "none.toml"))
    return shut


def test_price_reads_an_item_from_stdin(monkeypatch, capsys, closed):
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(DIVINE))
    assert cli.main(["price", "--no-trade"]) == 0
    out = capsys.readouterr().out
    assert "Divine Orb" in out and "1 div" in out
    assert closed == [True]


def test_price_reads_every_item_in_a_file(tmp_path, capsys, closed):
    path = tmp_path / "items.txt"
    path.write_text(f"{DIVINE}\n\nnot an item\n\n{CHAOS}\n")
    assert cli.main(["price", "--no-trade", "-f", str(path)]) == 0
    out = capsys.readouterr().out
    assert out.index("Divine Orb") < out.index("Chaos Orb")
    assert "not an item" not in out


def test_price_without_an_item_says_so_and_fails(monkeypatch, capsys, closed):
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("hello\n\nthere"))
    assert cli.main(["price", "--no-trade"]) == 2
    heard = capsys.readouterr()
    assert "no item text found" in heard.err and heard.out == ""
    assert closed == [True]


def test_an_index_that_is_down_is_one_line_not_a_traceback(monkeypatch, capsys, closed):
    def down(*_args, **_kw):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(Scout, "league", down)
    assert cli.main(["leagues"]) == 1
    assert capsys.readouterr().err == "error: no route\n"
    assert closed == [True], "the cache is closed on the way out too"


@pytest.mark.parametrize("current, warned", [
    (["Runes of Aldur"], False),
    (["Runes of Aldur", "Forbidden Rites"], True),
])
def test_leagues_warns_only_when_two_run_at_once(monkeypatch, capsys, closed,
                                                 current, warned):
    monkeypatch.setattr(Scout, "current", current)
    assert cli.main(["leagues"]) == 0
    out = capsys.readouterr().out
    assert "Runes of Aldur (runes)" in out and "320.0 exalted" in out
    assert ("to choose" in out) is ("Forbidden Rites" in out) is warned


def _watch(monkeypatch, texts):
    """Run a watch session over `texts`, one copy each."""
    monkeypatch.setattr(clipboard, "describe_backend", lambda: "test")
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    args = types.SimpleNamespace(poll=1, no_trade=True)
    cfg = types.SimpleNamespace(user_agent="sox/test", status="any", league=None,
                                max_searches=4, force=False)
    # The feed is handed over once; the loop ends when it does.
    return cli.run_watch(args, cfg, None, Scout(), LEAGUE, iter(texts))


def test_a_watch_session_prices_each_copy_and_skips_the_rest(monkeypatch, capsys):
    assert _watch(monkeypatch, [DIVINE, "a chat message", CHAOS]) == 0
    out = capsys.readouterr().out
    assert "Divine Orb" in out and "Chaos Orb" in out
    assert "a chat message" not in out


@pytest.mark.parametrize("failure, said", [
    (httpx.ReadTimeout("too slow"), "ReadTimeout: too slow"),
    (KeyError("mods"), "unexpected KeyError"),
])
def test_an_item_that_fails_does_not_end_the_session(monkeypatch, capsys, failure, said):
    real, seen = cli.price_item, []

    def flaky(item, *args, **kw):
        seen.append(item)
        if len(seen) == 1:
            raise failure
        return real(item, *args, **kw)

    monkeypatch.setattr(cli, "price_item", flaky)
    assert _watch(monkeypatch, [DIVINE, CHAOS]) == 0
    out = capsys.readouterr().out
    assert said in out
    assert "Chaos Orb" in out.split(said)[1], "the next copy is still priced"


def test_a_stale_snapshot_is_said_and_a_fresh_one_is_not(monkeypatch, capsys):
    age = {"s": cli.STALE_SNAPSHOT_S}
    monkeypatch.setattr(Snapshot, "age", lambda _self: age["s"])
    cli._warn_if_stale(Snapshot({}, 1.0))
    assert capsys.readouterr().out.strip()
    for age["s"] in (cli.STALE_SNAPSHOT_S - 1, None):
        cli._warn_if_stale(Snapshot({}, 1.0))
        assert capsys.readouterr().out == ""


def test_the_best_roll_comes_from_the_item_before_the_template():
    entry = IndexEntry("X", 1.0, 1, {"explicit_mods": ["+(0-100) to maximum Life"]})
    item = {"explicitMods": ["+20 to maximum Life"]}
    assert pricing.best_roll(item, entry) == pytest.approx(0.2)
    item["modRanges"] = {"+20 to maximum Life": (20.0, 10.0, 20.0)}
    assert pricing.best_roll(item, entry) == 1.0
    assert pricing.best_roll({"explicitMods": ["Cannot be Frozen"]}, None) is None


def test_a_roll_is_read_against_its_own_line_whatever_the_order():
    metadata = {"explicit_mods": ["(10-20)% increased Armour", "+(0-50) to Strength",
                                  "+(5-5) to Dexterity"],
                "implicit_mods": ["+(20-40) to maximum Life"]}
    mods = ["+30 to maximum Life", "+50 to Strength", "+9 to Intelligence",
            "+5 to Dexterity", "25% increased Armour"]
    # Unknown and unrolled lines are left out; a roll past the range counts full.
    assert roll_percentiles(mods, metadata) == [0.5, 1.0, 1.0]


@pytest.mark.parametrize("text, league, cache", [
    ('league = "Standard"\n', "Standard", None),
    ('cache_path = "~/x.sqlite"\n', None, Path.home() / "x.sqlite"),
])
def test_the_config_file_is_read(tmp_path, text, league, cache):
    path = tmp_path / "config.toml"
    path.write_text(text)
    cfg = load_config(path)
    assert cfg.league == league
    if cache:
        assert cfg.cache_path == cache


def test_a_listing_status_the_site_does_not_know_is_refused(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('status = "offline"\n')
    with pytest.raises(ValueError, match="offline"):
        load_config(path)


# --- with the trade site ---------------------------------------------------


class Trade:
    """The trade client, as far as starting up asks of it."""

    def __init__(self, *_args):
        pass

    def stats(self):
        return {"result": [{"id": "explicit", "label": "Explicit", "entries": [
            {"id": "explicit.stat_1", "text": "#% increased Zapping Speed", "type": "explicit"}]}]}


@pytest.fixture
def online(monkeypatch, closed):
    """Trade on and scripted; the list holds each `_price_item` call."""
    calls = []
    fills = Snapshot({"Divine Orb": (400.0, 1e6)}, None)

    def priced(item, index, rates, mod_index, *_rest):
        trade, _cache, cfg, exchange, fills_ = _rest[3:]
        calls.append(types.SimpleNamespace(rates=rates, mods=mod_index, trade=trade,
                                           cfg=cfg, exchange=exchange, fills=fills_))
        return cli.report.PricedItem(
            name=item["baseType"], item_class=pricing.classify(item), price_ex=None,
            source="unpriced", tag="junk", searches_used=2)

    monkeypatch.setattr(cli, "TradeClient", Trade)
    monkeypatch.setattr(cli, "ExchangeClient", lambda *_args: "exchange")
    monkeypatch.setattr(cli, "price_item", priced)
    monkeypatch.setattr(cli, "exchange_rates",
                        lambda _ex, rates, fills: {**rates, "divine": fills.get("Divine Orb")[0]})
    monkeypatch.setattr(Scout, "exchange_fills", lambda *_a, **_kw: fills, raising=False)
    monkeypatch.setattr(Scout, "cached_fills", lambda *_a: fills, raising=False)
    return calls


@pytest.mark.parametrize("flags, trade, force", [
    ([], True, False), (["--force"], True, True), (["--no-trade"], False, False),
])
def test_the_flags_reach_the_pricer(monkeypatch, online, flags, trade, force):
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(DIVINE))
    assert cli.main(["price", *flags]) == 0
    (call,) = online
    assert (isinstance(call.trade, Trade), call.exchange == "exchange") == (trade, trade)
    assert call.cfg.force is force
    assert call.rates["divine"] == (400.0 if trade else 320.0), "fills beat the index"
    assert bool(call.fills) is trade


def test_a_mod_only_the_trade_site_knows_can_be_searched(online):
    """Dropped, it is left off every search and the item reads as a plainer one."""
    listed = cli.load_mods()
    plain, full = cli._mod_index(listed, None), cli._mod_index(listed, Trade())
    assert len(full) == len(plain) + 1
    assert set(plain) < set(full)


@pytest.mark.parametrize("flag, config, asked", [
    ([], "", False), (["--hardcore"], "", True), ([], "hardcore = true\n", True),
])
def test_hardcore_is_asked_for_by_flag_or_by_config(monkeypatch, tmp_path, capsys, closed,
                                                    flag, config, asked):
    path, seen = tmp_path / "config.toml", []
    path.write_text(config)
    monkeypatch.setattr(cli, "load_config", lambda _path: load_config(path))
    monkeypatch.setattr(Scout, "league",
                        lambda _self, _name, hardcore: seen.append(hardcore) or LEAGUE)
    assert cli.main([*flag, "leagues"]) == 0
    assert seen == [asked]
    assert capsys.readouterr().out.startswith("current league : ")


@pytest.mark.parametrize("should, entry, category, force, wanted", [
    (True, "indexed", None, False, True), (False, "indexed", "Bows", True, True),
    (False, "indexed", "Bows", False, False), (False, None, "Bows", False, True),
    (False, None, "Fishing Rods", False, False),
])
def test_a_search_is_spent_on_what_the_index_cannot_price(should, entry, category, force,
                                                          wanted):
    item = {"itemClass": category, "baseType": "X", "rarity": "Rare", "frameType": 2}
    verdict = types.SimpleNamespace(should_search=should)
    assert pricing.wants_search(verdict, entry, item, force) is wanted


def test_without_force_said_no_search_is_forced():
    verdict = types.SimpleNamespace(should_search=False)
    assert pricing.wants_search(verdict, "indexed", {}) is False


def test_a_session_with_trade_on_counts_and_shows_what_is_left(monkeypatch, capsys, online):
    from sox.ggg.governor import Budget

    session = types.SimpleNamespace(budget=lambda name: Budget(11, 15, 60),
                                    down=lambda name: 0.0)
    monkeypatch.setattr(cli, "_ggg_session", lambda *_args: session)
    monkeypatch.setattr(clipboard, "describe_backend", lambda: "test")
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    args = types.SimpleNamespace(poll=1, no_trade=False)
    cfg = types.SimpleNamespace(user_agent="x", status="any", league=None,
                                max_searches=4, force=False)
    assert cli.run_watch(args, cfg, None, Scout(), LEAGUE, iter([DIVINE, CHAOS])) == 0
    out = capsys.readouterr().out
    assert "1 div = 400 ex" in out
    assert "2 junk" in out and "unpriced" not in out and "4 searches" in out
    assert "11/15 left (60s window)" in out
    assert [call.rates["divine"] for call in online] == [400.0, 400.0]
    session.down = lambda name: 600.0
    assert cli._down(session) == 600.0 and cli._down(None) == 0.0
    assert cli._budget(None) is None


def test_a_refreshed_snapshot_changes_the_rate_between_two_items(monkeypatch, capsys, online):
    landed = iter([False, True])
    newer = Snapshot({"Divine Orb": (440.0, 1e6)}, None)

    class Fills(cli.LiveFills):
        def refresh(self, *_args, **_kw):
            pass

        def take_update(self):
            if next(landed):
                self._current = newer
                return True
            return False

    monkeypatch.setattr(cli, "LiveFills", Fills)
    monkeypatch.setattr(cli, "_ggg_session", lambda *_args: None)
    monkeypatch.setattr(clipboard, "describe_backend", lambda: "test")
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    args = types.SimpleNamespace(poll=1, no_trade=False)
    cfg = types.SimpleNamespace(user_agent="x", status="any", league=None,
                                max_searches=4, force=False)
    cli.run_watch(args, cfg, None, Scout(), LEAGUE, iter([DIVINE, CHAOS]))
    assert [call.rates["divine"] for call in online] == [400.0, 440.0]
    assert capsys.readouterr().out.count("1 div = 440 ex") == 1
