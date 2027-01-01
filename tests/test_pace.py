"""One request budget for every run on this machine.

Each `sox price` is a process of its own. Started knowing nothing, a row of them
sent one blind request each and went over the 30-in-300-seconds clause, which
locked the search for half an hour (live, 2026-12-28).
"""

import json
from pathlib import Path

import httpx
import pytest

from sox import cli
from sox.config import Config
from sox.ggg.governor import SEARCH_DOWN_AFTER, RateGovernor
from sox.ggg.pace import PaceFile
from sox.ggg.session import GGGSession, SearchDown

SEARCH = "https://www.pathofexile.com/api/trade2/search/poe2/Standard"


class Server:
    """The trade site's search limit, counted and punished as it does it."""

    clauses = ((5, 10, 60), (15, 60, 300), (30, 300, 1800))

    def __init__(self, clock):
        self.clock, self.hits, self.until, self.refused = clock, [], 0.0, 0

    def __call__(self, request):
        now = self.clock()
        if now < self.until:
            self.refused += 1
            return httpx.Response(429, headers={"Retry-After": str(int(self.until - now) + 1)})
        self.hits.append(now)
        counts = [sum(now - t < period for t in self.hits) for _, period, _ in self.clauses]
        for count, (limit, _, restriction) in zip(counts, self.clauses):
            if count > limit:
                self.refused += 1
                self.until = max(self.until, now + restriction)
        rules = ",".join(":".join(map(str, clause)) for clause in self.clauses)
        state = ",".join(f"{count}:{period}:0"
                         for count, (_, period, _) in zip(counts, self.clauses))
        return httpx.Response(429 if now < self.until else 200, json={}, headers={
            "X-Rate-Limit-Rules": "Ip", "X-Rate-Limit-Ip": rules,
            "X-Rate-Limit-Ip-State": state})


class World:
    """One wall clock, and processes that each count time from their own start."""

    def __init__(self, path):
        self.now, self.path = 1_798_000_000.0, path
        self.server = Server(lambda: self.now)

    def sleep(self, seconds):
        self.now += seconds

    def process(self, stored=True):
        born = self.now - 7.0
        store = PaceFile(self.path) if stored else None
        return GGGSession(
            lambda name: RateGovernor(clock=lambda: self.now - born, sleeper=self.sleep,
                                      name=name, store=store, wall=lambda: self.now),
            httpx.Client(transport=httpx.MockTransport(self.server)), "sox-test")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path / "pace.json")


def ask(world, session):
    """One search, waiting out a refusal as a patient user would."""
    while True:
        try:
            return session.get(SEARCH)
        except SearchDown as down:
            world.sleep(down.seconds)


def test_a_row_of_runs_never_goes_over_the_limit(world):
    for _ in range(80):
        ask(world, world.process())
    assert world.server.refused == 0
    assert len(world.server.hits) == 80


def test_without_the_file_the_same_row_is_locked_out(world):
    """The case above is only worth something if this server would refuse it."""
    for _ in range(80):
        ask(world, world.process(stored=False))
    assert world.server.refused > 0


def test_two_runs_at_once_count_each_other(world):
    first, second = world.process(), world.process()
    for _ in range(40):
        ask(world, first)
        ask(world, second)
    assert world.server.refused == 0


def test_a_request_on_its_way_is_counted_before_it_is_answered(world):
    world.process().get(SEARCH)
    seen = []

    def answer(request):
        seen.append(world.process().budget("search").remaining)
        return httpx.Response(200, json={})

    session = world.process()
    session._client = httpx.Client(transport=httpx.MockTransport(answer))
    session.get(SEARCH)
    assert seen == [3]


def test_a_lockout_is_known_to_the_next_run_without_asking(world):
    world.server.until = world.now + 1800
    with pytest.raises(SearchDown):
        world.process().get(SEARCH)
    assert world.server.refused == 1
    later = world.process()
    world.sleep(60)
    assert 1700 < later.down("search") < 1800
    with pytest.raises(SearchDown):
        later.get(SEARCH)
    assert world.server.refused == 1, "a locked search is not asked again"
    world.sleep(1800)
    assert world.process().down("search") == 0.0
    assert world.process().get(SEARCH).status_code == 200


def test_the_next_run_shows_the_budget_before_it_asks(world):
    session = world.process()
    for _ in range(3):
        session.get(SEARCH)
    assert world.process().budget("search").remaining == 2


def test_each_bucket_is_kept_apart(world):
    session = world.process()
    for _ in range(4):
        session.get(SEARCH)
    assert world.process().budget("fetch") is None


@pytest.mark.parametrize("content", ["", "{", "[]", '{"search": 3}', '{"search": {"rules": 1}}',
                                     '{"search": {"rules": [[1]], "sent": ["x"]}}'])
def test_a_damaged_file_is_replaced_not_believed(world, content):
    world.path.write_text(content)
    assert world.process().get(SEARCH).status_code == 200
    assert world.process().budget("search").remaining == 4


def test_a_place_that_cannot_be_written_only_loses_the_memory(tmp_path):
    (tmp_path / "file").write_text("")
    world = World(tmp_path / "file" / "pace.json")
    session = world.process()
    for _ in range(20):
        ask(world, session)
    assert world.server.refused == 0


def test_a_lockout_from_a_clock_set_wrong_is_ignored(world):
    world.server.until = world.now + 1800
    with pytest.raises(SearchDown):
        world.process().get(SEARCH)
    world.server.until = 0.0
    world.now -= 30 * 86400
    assert world.process().down("search") < SEARCH_DOWN_AFTER


WHY = "the wall screen of another project reads this file: tell it before the format changes"


def test_the_file_keeps_the_format_the_wall_screen_reads(world):
    """Rules as [name, hits, seconds, penalty], and every time in wall-clock
    seconds: a reader elsewhere counts the 6-hour window from them. Another
    shape leaves its bar empty without an error, so the raw file is compared."""
    world.server.clauses = ((5, 10, 60), (300, 21_600, 3600))
    session = world.process()
    started = world.now
    session.get(SEARCH)
    world.sleep(3)
    session.get(SEARCH)
    kept = json.loads(world.path.read_text())["search"]
    assert kept == {"rules": [["Ip", 5, 10, 60], ["Ip", 300, 21_600, 3600]],
                    "sent": [started, started + 3], "locked_until": 0}, WHY

    world.server.until = world.now + 1800
    with pytest.raises(SearchDown):
        session.get(SEARCH)
    locked = json.loads(world.path.read_text())["search"]["locked_until"]
    assert locked == pytest.approx(world.now + 1800, abs=2), WHY


def test_the_file_stays_where_the_wall_screen_looks(monkeypatch):
    opened = []
    monkeypatch.setattr(cli, "PaceFile", lambda path: opened.append(path))
    cli._ggg_session(Config(), None)
    assert opened == [Path.home() / ".local/share/sox/pace.json"], WHY
