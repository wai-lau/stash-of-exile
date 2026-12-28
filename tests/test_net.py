"""A dead route costs seconds, not the length of a slow answer.

A host's addresses are tried one after another and the connect timeout is
spent on each. With one 30 s timeout for everything, a poe2scout IPv6 address
that nothing answered on held every `sox watch` start for half a minute.
"""

import types

import pytest

from sox import cli
from sox.net import http_client


def test_the_connect_timeout_is_short_and_the_read_timeout_is_not():
    timeout = http_client().timeout
    assert timeout.connect <= 5
    assert timeout.read >= 20


def test_the_index_and_the_trade_site_both_connect_that_way(monkeypatch, tmp_path):
    seen = {}

    class Stop(Exception):
        pass

    def scout(client, *_args):
        seen["index"] = client.timeout.connect
        raise Stop

    monkeypatch.setattr(cli, "ScoutClient", scout)
    monkeypatch.setattr(cli, "Cache", lambda _path: None)
    with pytest.raises(Stop):
        cli.main(["leagues"])
    session = cli._ggg_session(types.SimpleNamespace(
        user_agent="sox/test", cache_path=tmp_path / "cache.sqlite"), None)
    seen["trade"] = session._client.timeout.connect
    assert max(seen.values()) <= 5
