"""Pacing to the second: when each request leaves, and what a server count,
a restriction or a 429 does to the next one.

A window counted one hit short or one second early is a breach, and a breach
costs up to an hour. These pin the edges the looser tests step over.
"""

import httpx
import pytest

from sox.ggg.governor import (
    MAX_BACKOFF,
    SEARCH_DOWN_AFTER,
    Budget,
    RateGovernor,
)
from sox.ggg.session import (
    MAX_429_RETRIES,
    GGGError,
    GGGSession,
    RateLimited,
    SearchDown,
    bucket,
)

SEARCH = "https://www.pathofexile.com/api/trade2/search/poe2/Standard"


def make(start=0.0):
    now, slept = [start], []

    def sleeper(seconds):
        slept.append(seconds)
        now[0] += seconds

    return RateGovernor(clock=lambda: now[0], sleeper=sleeper), now, slept


def teach(gov, clauses, state=None, rules="Ip"):
    headers = {"X-Rate-Limit-Rules": rules, "X-Rate-Limit-Ip": clauses}
    if state is not None:
        headers["X-Rate-Limit-Ip-State"] = state
    gov.observe(headers)


def leave(gov, now, count):
    stamps = []
    for _ in range(count):
        gov.before_request()
        gov.record_request()
        stamps.append(now[0])
    return stamps


def test_requests_leave_as_early_as_two_windows_allow_and_no_earlier():
    """Four usable hits per 10 s and fourteen per 60 s, both at once."""
    gov, now, _ = make()
    teach(gov, "5:10:60,15:60:300")
    assert leave(gov, now, 22) == (
        [0] * 4 + [10] * 4 + [20] * 4 + [30] * 2 + [60] * 4 + [70] * 4)


def test_a_small_window_is_used_whole_and_a_bigger_one_keeps_a_hit_back():
    small, now, _ = make()
    teach(small, "4:10:60")
    assert leave(small, now, 5) == [0, 0, 0, 0, 10]
    bigger, now, _ = make()
    teach(bigger, "5:10:60")
    assert leave(bigger, now, 5) == [0, 0, 0, 0, 10]


def test_a_hit_exactly_one_window_old_has_left_it():
    gov, now, _ = make()
    teach(gov, "2:10:60")
    gov.record_request()
    now[0] = 9.0
    assert gov.budget() == Budget(1, 2, 10)
    now[0] = 10.0
    assert gov.budget() == Budget(2, 2, 10)


def test_too_high_a_local_count_drops_the_oldest_hits():
    gov, now, _ = make()
    teach(gov, "4:10:60")
    for stamp in (0.0, 5.0, 8.0):
        now[0] = stamp
        gov.record_request()
    teach(gov, "4:10:60", "2:10:0")
    assert gov.budget().remaining == 2
    now[0] = 14.0
    assert gov.budget().remaining == 2, "the hits at 5 and 8 are the ones kept"
    now[0] = 15.0
    assert gov.budget().remaining == 3


def test_a_matching_count_leaves_the_history_alone():
    gov, now, _ = make()
    teach(gov, "4:10:60")
    for stamp in (0.0, 6.0):
        now[0] = stamp
        gov.record_request()
    teach(gov, "4:10:60", "2:10:0")
    now[0] = 10.0
    assert gov.budget().remaining == 3


def test_missing_hits_are_added_to_the_ones_already_counted():
    gov, now, _ = make()
    teach(gov, "9:10:60")
    now[0] = 5.0
    gov.record_request()
    teach(gov, "9:10:60", "4:10:0")
    assert gov.budget().remaining == 5
    now[0] = 14.0
    assert gov.budget().remaining == 5
    now[0] = 15.0
    assert gov.budget().remaining == 9


def test_a_hit_one_window_old_is_no_part_of_the_servers_count():
    gov, now, _ = make()
    teach(gov, "4:10:60")
    gov.record_request()
    now[0] = 10.0
    teach(gov, "4:10:60", "1:10:0")
    assert gov.budget().remaining == 3, "the one the server counts is another"


def test_a_state_shorter_than_the_rules_still_seeds_what_it_names():
    gov, _, _ = make()
    teach(gov, "9:10:60,30:60:300", "3:10:0")
    assert len(gov.rules) == 2
    assert gov.budget() == Budget(6, 9, 10)


def test_a_broken_clause_does_not_shift_the_state_beside_it():
    gov, _, _ = make()
    teach(gov, "9:10:60,oops,30:60:300", "1:10:0,oops,28:60:0")
    assert [r.period for r in gov.rules] == [10, 60]
    assert gov.budget() == Budget(2, 30, 60)


def test_a_rule_named_without_its_header_is_skipped():
    gov, _, _ = make()
    teach(gov, "9:10:60", rules="Account,Ip")
    assert [r.name for r in gov.rules] == ["Ip"]


def test_headers_that_teach_nothing_keep_the_rules_already_known():
    gov, _, _ = make()
    teach(gov, "9:10:60")
    teach(gov, "oops")
    assert [r.limit for r in gov.rules] == [9]


def test_a_one_second_restriction_is_waited_out():
    gov, _, _ = make()
    teach(gov, "9:10:60", "1:10:1")
    assert gov.wait() == 1


def test_no_restriction_is_no_wait():
    gov, _, slept = make()
    teach(gov, "9:10:60", "1:10:0")
    gov.before_request()
    assert gov.wait() == 0 and slept == []


def test_a_later_answer_never_shortens_a_restriction():
    gov, _, _ = make()
    teach(gov, "9:10:60", "1:10:50")
    teach(gov, "9:10:60", "1:10:5")
    assert gov.wait() == 50


def test_the_budget_never_goes_below_nothing():
    gov, _, _ = make()
    teach(gov, "4:10:60", "7:10:0")
    assert gov.budget() == Budget(0, 4, 10)


def test_equal_budgets_report_the_shorter_window():
    gov, _, _ = make()
    teach(gov, "9:60:300,9:10:60")
    assert gov.budget() == Budget(9, 9, 10)


def test_a_lockout_before_any_rules_is_still_known():
    gov, now, _ = make()
    assert gov.wait() == 0.0
    assert gov.on_429(120.0) is False
    assert gov.wait() == 120.0
    now[0] = 120.0
    assert gov.wait() == 0.0


def test_a_wait_of_exactly_the_lockout_length_is_a_lockout():
    gov, _, slept = make()
    assert gov.on_429(SEARCH_DOWN_AFTER) is False and slept == []
    gov, _, slept = make()
    assert gov.on_429(SEARCH_DOWN_AFTER - 1) is True
    assert slept == [SEARCH_DOWN_AFTER - 1]


def test_backoff_doubles_to_its_cap_and_starts_over_after_an_answer():
    gov, _, slept = make()
    assert all(gov.on_429(None) is True for _ in range(8))
    assert slept == [5, 10, 20, 40, 80, 160, 300, 300] and slept[-1] == MAX_BACKOFF
    gov.on_success()
    gov.on_429(None)
    assert slept[-1] == 5


# --- the session on top of it -------------------------------------------


def session(handler, clock=lambda: 0.0):
    governors = {}

    def factory(name):
        return governors.setdefault(
            name, RateGovernor(clock=clock, sleeper=lambda s: None))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GGGSession(factory, client, user_agent="sox-test"), governors


@pytest.mark.parametrize("url,name", [
    (SEARCH, "search"),
    ("https://www.pathofexile.com/api/trade2/fetch/a,b?query=q", "fetch"),
    ("https://www.pathofexile.com/api/trade2/", "other"),
    ("https://www.pathofexile.com/api/leagues", "other"),
])
def test_a_url_is_charged_to_its_own_bucket(url, name):
    assert bucket(url) == name


def test_an_endless_429_is_tried_a_fixed_number_of_times():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    door, _ = session(handler)
    with pytest.raises(RateLimited) as caught:
        door.get(SEARCH)
    assert not isinstance(caught.value, SearchDown)
    assert len(calls) == MAX_429_RETRIES + 1 == 4


def test_a_bucket_is_down_from_exactly_the_lockout_length():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})

    now = [0.0]
    door, _ = session(handler, clock=lambda: now[0])
    assert door.down("search") == 0.0, "a bucket never asked is not down"
    with pytest.raises(SearchDown) as caught:
        door.get(SEARCH)
    assert caught.value.seconds == 120
    now[0] = 120 - SEARCH_DOWN_AFTER
    assert door.down("search") == SEARCH_DOWN_AFTER
    with pytest.raises(SearchDown):
        door.get(SEARCH)
    assert len(calls) == 1, "a locked bucket is not asked"
    now[0] += 1
    assert door.down("search") == 0.0


@pytest.mark.parametrize("status", [400, 500])
def test_an_error_status_is_raised_with_the_start_of_its_text(status):
    door, _ = session(lambda r: httpx.Response(status, text="x" * 900))
    with pytest.raises(GGGError) as caught:
        door.get(SEARCH)
    assert str(caught.value).count("x") - SEARCH.count("x") == 300


def test_a_redirect_is_handed_back_and_not_followed():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"Location": "https://example.com/"})

    door, _ = session(handler)
    assert door.get(SEARCH).status_code == 302 and len(calls) == 1
