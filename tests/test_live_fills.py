"""The exchange fills as a watch session sees them.

poe2scout's snapshot is hourly and a session runs for days, so it is read
at startup and again every hour. Waiting for the request before the first
item prices is the wrong trade too: the cache holds the last snapshot, so
the session starts on that and each fresh one lands when it lands.
"""

import threading

from sox.scout import LiveFills, Snapshot

OLD = Snapshot({"Divine Orb": (340.0, 1_000_000.0)}, epoch=1000.0)
NEW = Snapshot({"Divine Orb": (360.0, 2_000_000.0)}, epoch=4600.0)


def test_startup_reads_the_old_fills():
    fills = LiveFills(OLD)
    assert fills.get("Divine Orb") == (340.0, 1_000_000.0)
    assert fills.get("Chaos Orb", (0.0, 0.0)) == (0.0, 0.0)
    assert bool(fills)
    assert not LiveFills(Snapshot({}, None))


def test_the_old_fills_stand_until_the_fetch_lands():
    gate = threading.Event()

    def fetch():
        gate.wait()
        return NEW

    fills = LiveFills(OLD)
    worker = fills.refresh(fetch)
    assert fills.take_update() is False
    assert fills.get("Divine Orb") == (340.0, 1_000_000.0)
    gate.set()
    worker.join()
    assert fills.take_update() is True
    assert fills.get("Divine Orb") == (360.0, 2_000_000.0)


def test_an_update_is_taken_once():
    fills = LiveFills(OLD)
    fills.refresh(lambda: NEW).join()
    assert fills.take_update() is True
    assert fills.take_update() is False


def test_an_empty_fetch_keeps_the_old_fills():
    """A failed or empty snapshot is not news; the old figures stay."""
    fills = LiveFills(OLD)
    fills.refresh(lambda: Snapshot({}, None)).join()
    assert fills.take_update() is False
    assert fills.get("Divine Orb") == (340.0, 1_000_000.0)


def test_a_fetch_that_raises_keeps_the_old_fills():
    def fetch():
        raise RuntimeError("poe2scout down")

    fills = LiveFills(OLD)
    fills.refresh(fetch).join()
    assert fills.take_update() is False
    assert fills.get("Divine Orb") == (340.0, 1_000_000.0)


def test_age_is_measured_from_the_snapshot_epoch():
    """Not from when it was fetched: a fresh fetch of a day-old snapshot is
    a day old."""
    fills = LiveFills(OLD)
    assert fills.age(now=1000.0 + 3 * 3600) == 3 * 3600
    fills.refresh(lambda: NEW).join()
    fills.take_update()
    assert fills.age(now=4600.0 + 60) == 60


def test_no_epoch_is_no_age():
    assert LiveFills(Snapshot({}, None)).age(now=5.0) is None


def test_the_fetch_runs_again_on_an_interval():
    """A session runs for days; the snapshot is hourly. Read once at
    startup, the figures a session holds are as old as the session."""
    calls = []
    third = threading.Event()

    def fetch():
        calls.append(1)
        if len(calls) >= 3:
            third.set()
        return Snapshot({"Divine Orb": (300.0 + len(calls), 1.0)}, epoch=float(len(calls)))

    fills = LiveFills(OLD)
    worker = fills.refresh(fetch, every=0.01)
    assert third.wait(timeout=2), "fetch never ran a third time"
    fills.stop()
    worker.join(timeout=2)
    assert not worker.is_alive()
    assert fills.take_update() is True
    assert fills.epoch >= 3.0


def test_a_fetch_that_raises_does_not_end_the_interval():
    """poe2scout down for an hour must not mean down for the session."""
    calls = []
    landed = threading.Event()

    def fetch():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("poe2scout down")
        landed.set()
        return NEW

    fills = LiveFills(OLD)
    worker = fills.refresh(fetch, every=0.01)
    assert landed.wait(timeout=2), "fetch never ran again after raising"
    fills.stop()
    worker.join(timeout=2)
    assert fills.take_update() is True
    assert fills.get("Divine Orb") == (360.0, 2_000_000.0)


def test_stop_ends_a_pending_interval_at_once():
    fills = LiveFills(OLD)
    worker = fills.refresh(lambda: NEW, every=3600)
    fills.stop()
    worker.join(timeout=2)
    assert not worker.is_alive()
