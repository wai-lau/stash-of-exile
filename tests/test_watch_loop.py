"""The watch loop's exit behaviour.

Ctrl+C is how you copy an item in Path of Exile. Pressing it while the
terminal has focus instead of the game used to end the session, so Ctrl-D
stops and Ctrl+C only says so.

This file exists because run_watch had no test at all, which is how a
NameError in the loop body once shipped with every other test green.
"""

import io
import re
import types
from pathlib import Path
from unittest import mock

from sox import cli, clipboard


class _Scout:
    def prices(self, _league):
        return {}

    def currency_rates(self, _index):
        return {"exalted": 1.0, "divine": 320.0}


LEAGUE = types.SimpleNamespace(value="Rise of the Abyssal", short="Abyss",
                               divine_price_ex=320.0)
ARGS = types.SimpleNamespace(poll=1, no_trade=True)
CFG = types.SimpleNamespace(user_agent="sox/test", status="any", league=None,
                            max_searches=4, force=False)


def _run(monkeypatch, feed, *, tty=True):
    monkeypatch.setattr(clipboard, "watch", lambda _poll: feed())
    monkeypatch.setattr(clipboard, "describe_backend", lambda: "test")
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: tty, raising=False)
    # The EOF watcher would interrupt the main thread out from under the test.
    monkeypatch.setattr(cli.threading, "Thread", lambda **kw: types.SimpleNamespace(start=lambda: None))
    return cli.run_watch(ARGS, CFG, None, _Scout(), LEAGUE)


def test_ctrl_c_does_not_end_the_session(monkeypatch, capsys):
    """The copy key must not kill the feed; it prints what actually stops."""
    rounds = []

    def feed():
        rounds.append(1)
        if len(rounds) < 3:
            raise KeyboardInterrupt
        return iter(())  # third pass: clipboard closes normally

    assert _run(monkeypatch, feed) == 0
    assert len(rounds) == 3, "the loop restarted after each interrupt"
    out = capsys.readouterr().out
    assert out.count("press Ctrl-D to stop") == 2


def test_ctrl_d_ends_the_session(monkeypatch, capsys):
    """EOF sets the stop flag, so the interrupt it raises exits, not hints."""
    events = []
    real_event = cli.threading.Event
    monkeypatch.setattr(cli.threading, "Event",
                        lambda: events.append(real_event()) or events[-1])

    def feed():
        # Stand in for the EOF watcher firing: it sets the loop's stop flag,
        # then interrupts the main thread to break it out of the poll. The
        # session makes other flags before that one (the fills refresher's
        # stop), so every flag it made is set — the loop reads only its own.
        for event in events:
            event.set()
        raise KeyboardInterrupt

    assert _run(monkeypatch, feed) == 0
    assert "press Ctrl-D to stop" not in capsys.readouterr().out


def test_eof_on_stdin_raises_the_interrupt_that_stops_the_loop():
    """Ctrl-D is only EOF on stdin; the loop is blocked polling the clipboard
    and never reads it, so the watcher has to interrupt the main thread."""
    import threading

    stop = threading.Event()
    fired = threading.Event()
    with mock.patch.object(cli.sys, "stdin", io.StringIO("")), \
            mock.patch.object(cli._thread, "interrupt_main", fired.set):
        cli._stop_on_eof(stop)
    assert stop.is_set() and fired.is_set()


def test_without_a_tty_ctrl_c_still_exits(monkeypatch, capsys):
    """There is no Ctrl-D to press when stdin is a pipe, so suppressing
    Ctrl+C there would leave no way out at all."""
    def feed():
        raise KeyboardInterrupt

    assert _run(monkeypatch, feed, tty=False) == 0
    assert "press Ctrl-D to stop" not in capsys.readouterr().out


def test_the_banner_names_the_build_it_is_running():
    """A running feed cannot pick up a fix: the module is imported once and
    the PowerShell watcher is a child process started with it.

    One session repriced the same amulet 1,473 times against a bug that had
    already been fixed and pushed, and nothing on screen could say whether
    that build was the one running.
    """
    import subprocess

    from sox import __version__, watch

    head = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    assert watch.revision() == head
    assert f"{__version__}+{head}" in watch.banner("Runes of Aldur", 382.0, "test")


def test_the_banner_survives_a_checkout_without_git(monkeypatch, tmp_path):
    """Installed from a wheel there is no .git to read, and the version alone
    is what there is to say."""
    from sox import __version__, watch

    monkeypatch.setattr(watch, "__file__", str(tmp_path / "sox" / "watch.py"))
    assert watch.revision() is None
    assert __version__ in watch.banner("Runes of Aldur", 382.0, "test")


def test_the_banner_reads_worktrees_and_packed_refs(monkeypatch, tmp_path):
    """A worktree's .git is a file, and a gc moves the branch into
    packed-refs; both used to drop the commit from the banner."""
    from sox import watch

    common = tmp_path / "main.git"
    wt = common / "worktrees" / "wt"
    wt.mkdir(parents=True)
    (wt / "HEAD").write_text("ref: refs/heads/topic\n")
    (wt / "commondir").write_text("../..\n")
    (common / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted\n"
        "1111111aaaa refs/heads/master\n2222222bbbb refs/heads/topic\n")
    (tmp_path / "co").mkdir()
    (tmp_path / "co" / ".git").write_text(f"gitdir: {wt}\n")
    monkeypatch.setattr(watch, "__file__", str(tmp_path / "co" / "src" / "sox" / "watch.py"))
    assert watch.revision() == "2222222"


def test_the_clipboard_is_open_before_the_network_is_touched(monkeypatch, capsys):
    """Opened last, the clipboard counted every item copied during a slow
    start as already there, and the feed sat silent on all of them."""
    order = []

    class Scout(_Scout):
        def __init__(self, *_args):
            pass

        def league(self, *_args, **_kw):
            order.append("network")
            return LEAGUE

    def listen(_poll):
        order.append("clipboard")
        return iter(())

    monkeypatch.setattr(cli, "ScoutClient", Scout)
    monkeypatch.setattr(cli, "Cache",
                        lambda _path: types.SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(clipboard, "listen", listen)
    monkeypatch.setattr(clipboard, "watch", lambda _poll: order.append("reopened"))
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    assert cli.main(["watch", "--no-trade"]) == 0
    assert order == ["clipboard", "network"], "and the loop reads that same feed"


def test_an_interrupt_leaves_the_startup_feed_for_a_new_one(monkeypatch, capsys):
    """The feed dies with the interrupt that crosses it, so the next round
    has to open its own."""
    def first():
        raise KeyboardInterrupt
        yield

    opened = []
    monkeypatch.setattr(clipboard, "watch", lambda _poll: opened.append(1) or iter(()))
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(cli.threading, "Thread",
                        lambda **kw: types.SimpleNamespace(start=lambda: None))
    assert cli.run_watch(ARGS, CFG, None, _Scout(), LEAGUE, first()) == 0
    assert opened == [1]


def test_the_total_adds_up_the_low_prices_on_screen(monkeypatch, capsys):
    """Three rares at 1, 2 and no market price: 3 ex and two priced, whatever
    their mods say (owner rule, 2027-01-01). It had counted 23 ex for the first."""
    from sox.report import PricedItem
    from sox.valuation.classify import ItemClass
    from sox.valuation.worth import Worth

    fields = dict(item_class=ItemClass.GEAR, worth=Worth(23.0, (), (), 3.1, 700, "2026-12-29"))
    answers = iter([
        PricedItem("A", price_ex=1.0, source="trade", tag="exact", listings=10,
                   matches=145, p25_ex=3.0, median_ex=7.0, **fields),
        PricedItem("B", price_ex=2.0, source="trade", tag="exact", listings=10,
                   matches=90, p25_ex=40.0, median_ex=60.0, skewed=True, **fields),
        PricedItem("C", price_ex=None, source="unpriced", tag="unpriced:above-market", **fields)])
    monkeypatch.setattr(cli, "price_item", lambda *args, **kw: next(answers))
    text = (Path(__file__).parent / "fixtures" / "items" / "RareItem.txt").read_text()
    fed = iter([[text] * 3])
    monkeypatch.setattr(cli.threading, "Timer", lambda *args: mock.Mock())
    assert _run(monkeypatch, lambda: iter(next(fed, ()))) == 0
    out = re.sub(r"\033\[[\d;]*m", "", capsys.readouterr().out)
    totals = [line for line in out.splitlines() if line.startswith("total ")]
    assert [line.split("  ·  ")[:2] for line in totals] == [
        ["total 1 ex (0.0 div)", "1 priced"], *[["total 3 ex (0.0 div)", "2 priced"]] * 3
    ], "one after each, and the last again when the session ends"
    assert "by the mods alone" not in out and out.count("  list at ") == 3
