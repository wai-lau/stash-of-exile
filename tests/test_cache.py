"""On-disk cache.

The cache is an optimisation, never a dependency: if it cannot be read or
written the tool still prices items, it just pays the API calls again.
"""

import os

from sox.cache import TTL, Cache


def test_round_trips_json_values(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    cache.put("index_price", "Mageblood", {"price": 135416.55}, ttl=60)
    assert cache.get("index_price", "Mageblood") == {"price": 135416.55}
    cache.close()


def test_missing_key_returns_none(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    assert cache.get("index_price", "nope") is None
    cache.close()


def test_expired_entry_returns_none(tmp_path):
    now = [1000.0]
    cache = Cache(tmp_path / "c.sqlite", clock=lambda: now[0])
    cache.put("index_price", "k", "v", ttl=10)
    now[0] = 1009.0
    assert cache.get("index_price", "k") == "v"
    now[0] = 1011.0
    assert cache.get("index_price", "k") is None
    cache.close()


def test_persists_across_instances(tmp_path):
    path = tmp_path / "c.sqlite"
    first = Cache(path)
    first.put("stats_data", "stats", [1, 2, 3], ttl=3600)
    first.close()
    second = Cache(path)
    assert second.get("stats_data", "stats") == [1, 2, 3]
    second.close()


def test_ttls_match_the_spec():
    assert TTL["stats_data"] == 7 * 86400
    assert TTL["filters_data"] == 7 * 86400
    assert TTL["index_price"] == 6 * 3600
    assert TTL["trade_price"] == 12 * 3600


def test_survives_the_database_being_deleted_underneath_it(tmp_path):
    """A watch session must not die because the cache file went away.

    Deleting the file leaves the open connection pointing at an unlinked
    inode, and the next write raises "attempt to write a readonly database".
    """
    path = tmp_path / "c.sqlite"
    cache = Cache(path)
    cache.put("index_price", "k", "v", ttl=60)

    path.unlink()
    cache.put("index_price", "k2", "v2", ttl=60)      # must not raise
    assert cache.get("index_price", "k2") in (None, "v2")
    cache.close()


def test_survives_an_unwritable_location(tmp_path):
    """An unusable cache degrades to no cache, never to a crash."""
    directory = tmp_path / "locked"
    directory.mkdir()
    cache = Cache(directory / "c.sqlite")
    cache.close()
    os.chmod(directory, 0o500)
    try:
        broken = Cache(directory / "other.sqlite")
        broken.put("index_price", "k", "v", ttl=60)   # must not raise
        assert broken.get("index_price", "k") is None
        broken.close()
    finally:
        os.chmod(directory, 0o700)


def test_an_expired_entry_can_still_be_peeked(tmp_path):
    """A watch session starts on whatever the cache last held — stale beats
    nothing while the fresh snapshot is still on its way."""
    now = [1000.0]
    cache = Cache(tmp_path / "c.sqlite", clock=lambda: now[0])
    cache.put("t", "k", {"a": 1}, ttl=10)
    now[0] += 11
    assert cache.get("t", "k") is None
    assert cache.peek("t", "k") == {"a": 1}


def test_peeking_a_missing_key_is_none(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    assert cache.peek("t", "missing") is None


def test_a_write_from_another_thread_is_read_here(tmp_path):
    """The exchange snapshot is fetched on a thread and read on the main
    one. sqlite ties a connection to the thread that opened it; a cache
    that reconnects on every crossing loses the row to whichever thread
    asks next."""
    import threading

    cache = Cache(tmp_path / "c.sqlite")
    cache.put("t", "main", 1, ttl=60)
    worker = threading.Thread(target=lambda: cache.put("t", "thread", 2, ttl=60))
    worker.start()
    worker.join()
    assert cache.get("t", "thread") == 2
    assert cache.get("t", "main") == 1


def test_the_write_that_finds_the_file_gone_is_kept(tmp_path):
    """It reconnects and writes again, so one lost file costs its old rows
    and not the answer that was just paid for."""
    path = tmp_path / "c.sqlite"
    cache = Cache(path)
    cache.put("t", "old", 1, ttl=60)
    path.unlink()
    cache.put("t", "new", 2, ttl=60)
    assert cache.get("t", "new") == 2
    assert Cache(path).get("t", "new") == 2, "on disk, not in a file nobody can open"
    assert cache.get("t", "old") is None


def test_a_closed_cache_reads_nothing_and_opens_again_to_write(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    cache.put("t", "k", 1, ttl=60)
    cache.close()
    cache.close()                       # a second close is not an error
    assert cache.get("t", "k") is None
    cache.put("t", "k2", 2, ttl=60)
    assert cache.get("t", "k") == 1 and cache.get("t", "k2") == 2


def test_an_entry_lives_through_its_last_second(tmp_path):
    now = [1000.0]
    cache = Cache(tmp_path / "c.sqlite", clock=lambda: now[0])
    cache.put("t", "k", "v", ttl=10)
    now[0] = 1010.0
    assert cache.get("t", "k") == "v"


def test_how_long_each_answer_is_kept():
    """In seconds, so a changed factor shows. Too long is an old price."""
    assert TTL == {
        "filters_data": 604_800, "stats_data": 604_800, "exchange_static": 604_800,
        "trade_price": 43_200, "index_price": 21_600, "exchange_book": 21_600,
        "exchange_fills": 3_600, "leagues": 3_600,
    }
