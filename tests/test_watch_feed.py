"""The running total of a watch session, and the lines it is read off."""

import re
import types

import pytest

from sox import clipboard, watch


def plain(text: str) -> str:
    return re.sub(r"\x1b\[[\d;]*m", "", text)


def test_a_session_counts_each_item_once_and_in_one_place():
    seen = watch.Session()
    seen.record("Ring", 30.0, searches=1)
    seen.record("Bow", 90.0, searches=2)
    seen.record("Belt", 90.0, searches=0)
    seen.record("Boots", None, searches=1, junk=True)
    seen.record("Wand", None, searches=1)
    assert (seen.priced, seen.junk, seen.unpriced, seen.searches) == (3, 1, 1, 5)
    assert seen.total_ex == 210.0
    assert (seen.best_name, seen.best_ex) == ("Bow", 90.0), "the first of two equals"


def test_a_new_session_starts_from_nothing():
    fresh = watch.Session()
    assert (fresh.priced, fresh.junk, fresh.unpriced, fresh.searches,
            fresh.total_ex, fresh.best_ex) == (0,) * 6


@pytest.mark.parametrize("divine_ex, total", [
    (300.0, "total 1,350 ex (4.5 div)  "), (0.0, "total 1,350 ex  "),
])
def test_the_total_is_said_in_divines_when_their_price_is_known(divine_ex, total):
    assert total in plain(watch.status(watch.Session(priced=2, total_ex=1350.0), divine_ex))


def test_the_status_names_only_the_counts_there_are():
    line = plain(watch.status(watch.Session(priced=2, junk=1, unpriced=3, searches=4), 300.0))
    assert "2 priced  ·  1 junk  ·  3 unpriced  ·  4 searches\n" in line
    line = plain(watch.status(watch.Session(priced=2, searches=4), 300.0))
    assert "2 priced  ·  4 searches\n" in line


@pytest.mark.parametrize("period, said", [
    (60, "60s"), (61, "1min"), (3599, "59min"), (3600, "1h"), (21_600, "6h"),
])
def test_a_window_is_named_in_its_own_unit(period, said):
    assert watch._window(period) == said


def test_an_item_is_printed_whole_or_under_the_header_already_there():
    body = "Ring\n  type  rare\n  price  9 ex"
    whole = plain(watch.entry(body))
    assert re.fullmatch(r"\d\d:\d\d:\d\d Ring\n  type  rare\n  price  9 ex", whole)
    assert watch.body_lines(body) == "  type  rare\n  price  9 ex"
    assert re.fullmatch(r"\d\d:\d\d:\d\d Ring", plain(watch.entry("Ring")))


def test_a_wait_says_how_long_and_why():
    line = plain(watch.waiting_on_limit(12.4, "search limit"))
    assert "waiting 12s" in line and "(search limit)" in line
    assert "loading" in plain(watch.waiting("loading"))


def test_a_polled_clipboard_is_read_at_the_pace_asked_for(monkeypatch):
    waits, calls = [], []

    def run(command, **options):
        calls.append(options)
        return types.SimpleNamespace(stdout=f"copy {len(calls)}")

    monkeypatch.setattr(clipboard.subprocess, "run", run)
    monkeypatch.setattr(clipboard.time, "sleep", waits.append)
    monkeypatch.setattr(clipboard, "_powershell", lambda: None)
    monkeypatch.setattr(clipboard, "_polling_backend", lambda: ["xclip"])
    feed = clipboard.watch(250)
    assert [next(feed), next(feed)] == ["copy 2", "copy 3"]
    assert waits == [0.25, 0.25]
    assert calls[0]["text"] and calls[0]["capture_output"] and calls[0]["timeout"]


def test_the_windows_shell_is_looked_for_by_name(monkeypatch):
    monkeypatch.setattr(clipboard.shutil, "which",
                        lambda name: name if name == "pwsh.exe" else None)
    assert clipboard._powershell() == "pwsh.exe"
    assert clipboard.describe_backend().startswith("pwsh.exe ")
