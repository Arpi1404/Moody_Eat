"""Group votes: what is stored, who may see and change what, when a vote ends
and which plan wins.

Every test runs against both store backends.
"""

import json
import logging
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.api_core.exceptions import FailedPrecondition

import quest_store
import rate_limit
import vote_store
from curated_quests import CURATED_CITIES
from main import app
from tests.test_quest_store import _FakeDocument, _FakeFirestore, _FakeSnapshot

NOON = datetime(2026, 12, 25, 6, 30, tzinfo=timezone.utc)  # 12:00 in India
CLOSES = NOON + timedelta(hours=4)

ASHA = "asha-secret-aaaaaaaaaaaaaa"
KABIR = "kabir-secret-bbbbbbbbbbbbbb"
MEERA = "meera-secret-cccccccccccccc"
RAVI = "ravi-secret-dddddddddddddd"


class _Snapshot(_FakeSnapshot):
    def __init__(self, ref, data, update_time) -> None:
        super().__init__(data)
        self.id = ref._key[1]
        self.reference = ref
        self.update_time = update_time


class _Document(_FakeDocument):
    """Adds the time of the last write, and writes that depend on it."""

    def __init__(self, store, key) -> None:
        super().__init__(store.docs, key)
        self._store = store

    def get(self):
        found = _Snapshot(
            self, self._docs.get(self._key), self._store.written.get(self._key)
        )
        self._store.after_read()
        return found

    def create(self, data) -> None:
        super().create(data)
        self._store.touch(self._key)

    def update(self, data, option=None) -> None:
        if option is not None and self._key in self._docs:
            if option != self._store.written[self._key]:
                raise FailedPrecondition("the document was changed since")
        super().update(data)
        self._store.touch(self._key)


class _Query:
    def __init__(self, snaps) -> None:
        self._snaps = snaps

    def limit(self, count: int) -> "_Query":
        return _Query(self._snaps[:count])

    def stream(self):
        return iter(self._snaps)


class _Firestore(_FakeFirestore):
    def __init__(self) -> None:
        super().__init__()
        self.written: dict = {}
        self.writes = 0
        # Tests put another phone's ballot in here: it lands between the read
        # and the write of the one being tried.
        self.after_read = lambda: None

    def touch(self, key) -> None:
        self.writes += 1
        self.written[key] = self.writes

    def write_option(self, *, last_update_time):
        return last_update_time

    def collection(self, name: str):
        def document(doc_id: str) -> _Document:
            return _Document(self, (name, doc_id))

        def where(*, filter) -> _Query:
            assert filter.op_string == "<="
            return _Query(
                [
                    _Snapshot(document(key[1]), data, self.written.get(key))
                    for key, data in list(self.docs.items())
                    if key[0] == name and data[filter.field_path] <= filter.value
                ]
            )

        return SimpleNamespace(document=document, where=where)

    def get_all(self, refs):
        return [ref.get() for ref in reversed(list(refs))]


@pytest.fixture(autouse=True, params=["sqlite", "firestore"])
def store(request, tmp_path, monkeypatch):
    monkeypatch.setenv("QUEST_STORE_BACKEND", request.param)
    monkeypatch.setenv("QUEST_DB_PATH", str(tmp_path / "quests.db"))
    fake = _Firestore()
    monkeypatch.setattr("quest_store.firestore_client", lambda: fake)
    monkeypatch.setattr(vote_store.time, "sleep", lambda seconds: None)

    def everything_stored() -> str:
        if request.param == "firestore":
            return json.dumps({"/".join(k): v for k, v in fake.docs.items()}, default=str)
        return b"".join(p.read_bytes() for p in tmp_path.glob("quests.db*")).decode(
            "latin-1"
        )

    return SimpleNamespace(backend=request.param, dump=everything_stored, fake=fake)


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(rate_limit_enabled=False, rate_limit_per_minute=0),
    )


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Noon on 25 December, moved on by the tests that need it later."""
    now = SimpleNamespace(value=NOON)

    class _Datetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.value.astimezone(tz)

    monkeypatch.setattr("vote_store._now", lambda: now.value)
    monkeypatch.setattr("vote_routes.datetime", _Datetime)
    return now


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def _plan(title: str = "Evening out", *, day: str | None = "2026-12-25", **changes) -> dict:
    base = CURATED_CITIES[0].quests[0].model_dump(mode="json")
    return {**base, "title": title, "outing_date": day, **changes}


def _plans(*titles: str) -> list[dict]:
    return [_plan(title) for title in titles or ("First", "Second", "Third")]


def _as(secret: str) -> dict:
    return {"Authorization": f"Bearer {secret}"}


def _start(client, plans=None, *, secret=ASHA, closes_at=CLOSES):
    return client.post(
        "/api/vote",
        headers=_as(secret),
        json={"quests": plans or _plans(), "closes_at": closes_at.isoformat()},
    )


def _new(client, plans=None, **kwargs) -> str:
    answer = _start(client, plans, **kwargs)
    assert answer.status_code == 200, answer.text
    return answer.json()["code"]


def _vote(client, code: str, secret: str, choice: int, name: str | None = None):
    body = {"choice": choice} if name is None else {"choice": choice, "name": name}
    return client.post(f"/api/vote/{code}/ballot", headers=_as(secret), json=body)


def _see(client, code: str, secret: str | None = None, **params):
    headers = _as(secret) if secret else {}
    return client.get(f"/api/vote/{code}", headers=headers, params=params)


def _close(client, code: str, secret: str, choice: int):
    return client.post(
        f"/api/vote/{code}/close", headers=_as(secret), json={"choice": choice}
    )


# ── Starting one ──


def test_a_new_vote_shows_its_plans_and_no_votes(client):
    code = _new(client)
    seen = _see(client, code).json()
    assert [plan["quest"]["title"] for plan in seen["plans"]] == ["First", "Second", "Third"]
    assert seen["day"] == "2026-12-25"
    assert seen["closes_at"] == "2026-12-25T10:30:00+00:00"
    assert (seen["closed"], seen["winner"], seen["votes"]) == (False, None, 0)
    assert (seen["mine"], seen["maker"], seen["results"]) == (None, False, None)


def test_its_plans_are_ordinary_shared_plans(client):
    code = _new(client)
    for plan in _see(client, code).json()["plans"]:
        shared = client.get(f"/api/quest/stored/{plan['id']}")
        assert shared.json() == plan["quest"]


def test_looking_at_a_vote_does_not_count_as_opening_its_plans(client):
    code = _new(client)
    for _ in range(3):
        plans = _see(client, code).json()["plans"]
    assert quest_store.fetch_quest(plans[0]["id"], count_view=False).views == 0


def test_two_plans_are_enough(client):
    code = _new(client, _plans("One", "Two"))
    assert len(_see(client, code).json()["plans"]) == 2


@pytest.mark.parametrize("titles", [["One"], ["1", "2", "3", "4"]])
def test_one_plan_or_four_is_not_a_vote(client, titles):
    assert _start(client, _plans(*titles)).status_code == 422


def test_the_same_plan_twice_is_refused(client):
    answer = _start(client, [_plan("Same"), _plan("Same")])
    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "same_plan"


def test_a_plan_with_no_stops_is_refused(client):
    empty = _plan("Empty", stops=[], closed_days=None, photo_stop=None)
    assert _start(client, [_plan("Real"), empty]).status_code == 422


def test_a_vote_that_is_far_too_large_is_refused(client):
    plans = [_plan("a", narrative="x" * 400_000), _plan("b")]
    assert _start(client, plans).status_code == 413


@pytest.mark.parametrize(
    "days, expected",
    [
        (["2026-12-25", "2026-12-25"], "2026-12-25"),
        (["2026-12-25", None], "2026-12-25"),
        (["2026-12-25", "2026-12-26"], None),
        ([None, None], None),
    ],
)
def test_the_day_is_the_one_its_plans_agree_on(client, days, expected):
    plans = [_plan(f"Plan {i}", day=day) for i, day in enumerate(days)]
    assert _see(client, _new(client, plans)).json()["day"] == expected


@pytest.mark.parametrize(
    "asked, kept",
    [
        (NOON - timedelta(days=3), NOON + timedelta(minutes=10)),
        (NOON + timedelta(minutes=1), NOON + timedelta(minutes=10)),
        (NOON + timedelta(days=90), NOON + timedelta(days=14)),
        (CLOSES, CLOSES),
    ],
)
def test_a_wrong_clock_cannot_close_a_vote_at_once_or_never(client, asked, kept):
    code = _new(client, closes_at=asked)
    assert datetime.fromisoformat(_see(client, code).json()["closes_at"]) == kept


@pytest.mark.parametrize("closes_at", ["2026-12-25T16:00:00", "soon", None])
def test_a_closing_time_with_no_time_zone_is_refused(client, closes_at):
    answer = client.post(
        "/api/vote", headers=_as(ASHA), json={"quests": _plans(), "closes_at": closes_at}
    )
    assert answer.status_code == 422


# ── Voting ──


def test_a_tap_counts_and_shows_the_count(client):
    code = _new(client)
    seen = _vote(client, code, KABIR, 1).json()
    assert (seen["mine"], seen["votes"]) == (1, 1)
    assert [r["votes"] for r in seen["results"]] == [0, 1, 0]
    assert "plans" not in seen


def test_a_second_tap_moves_the_vote(client):
    code = _new(client)
    _vote(client, code, KABIR, 1)
    seen = _vote(client, code, KABIR, 2).json()
    assert [r["votes"] for r in seen["results"]] == [0, 0, 1]
    assert seen["votes"] == 1


def test_nobody_sees_the_count_before_voting(client):
    code = _new(client)
    _vote(client, code, KABIR, 1, "Kabir")
    for secret in (None, MEERA):
        seen = _see(client, code, secret).json()
        assert seen["votes"] == 1
        assert (seen["results"], seen["mine"], seen["my_name"]) == (None, None, "")
        assert "Kabir" not in json.dumps(seen)


def test_the_maker_sees_the_count_without_voting(client):
    code = _new(client)
    _vote(client, code, KABIR, 1, "Kabir")
    seen = _see(client, code, ASHA).json()
    assert (seen["maker"], seen["mine"]) == (True, None)
    assert seen["results"][1] == {"votes": 1, "names": ["Kabir"]}


def test_the_maker_can_vote_too(client):
    code = _new(client)
    seen = _vote(client, code, ASHA, 0, "Asha").json()
    assert (seen["maker"], seen["mine"], seen["votes"]) == (True, 0, 1)


def test_names_come_in_the_order_people_voted_without_your_own(client, clock):
    code = _new(client)
    for secret, name in ((KABIR, "Kabir"), (MEERA, ""), (RAVI, "Ravi")):
        _vote(client, code, secret, 0, name)
        clock.value += timedelta(minutes=1)
    seen = _see(client, code, RAVI).json()
    assert seen["results"][0] == {"votes": 3, "names": ["Kabir"]}
    assert seen["my_name"] == "Ravi"


def test_a_name_can_be_added_changed_and_taken_off(client):
    code = _new(client)
    assert _vote(client, code, KABIR, 0).json()["my_name"] == ""
    assert _vote(client, code, KABIR, 0, "  Kabir\n ").json()["my_name"] == "Kabir"
    # Moving the vote keeps the name.
    assert _vote(client, code, KABIR, 1).json()["my_name"] == "Kabir"
    assert _vote(client, code, KABIR, 1, "KB").json()["my_name"] == "KB"
    assert _vote(client, code, KABIR, 1, "").json()["my_name"] == ""


@pytest.mark.parametrize(
    "name", ["Dr.Priya", "J.R.R. Tolkien", "Raj 2004", "प्रियंका", "O'Neil", "x" * 24]
)
def test_names_people_have(client, name):
    code = _new(client)
    assert _vote(client, code, KABIR, 0, name).json()["my_name"] == name


@pytest.mark.parametrize(
    "name",
    [
        "x" * 25,
        "bit.ly/abc",
        "evil.com",
        "youtu.be",
        "free-phones.top",
        "www.here",
        "98765 43210",
        "9-8-7-6-5",
        "987 - 654 - 3210",
        "९८७६५ ४३२१०",
        "@kabir",
    ],
)
def test_a_name_is_no_place_for_links_or_numbers(client, name):
    code = _new(client)
    answer = _vote(client, code, KABIR, 0, name)
    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "bad_name"
    assert _see(client, code).json()["votes"] == 0


def test_a_name_is_kept_as_typed_for_the_page_to_escape(client):
    code = _new(client)
    _vote(client, code, KABIR, 0, "<b>Kabir<b>")
    assert _see(client, code, ASHA).json()["results"][0]["names"] == ["<b>Kabir<b>"]


@pytest.mark.parametrize("choice", [-1, 2, 3, "1st", None])
def test_only_a_plan_in_the_vote_can_be_picked(client, choice):
    code = _new(client, _plans("One", "Two"))
    assert _vote(client, code, KABIR, choice).status_code == 422
    assert _see(client, code).json()["votes"] == 0


def test_a_full_vote_takes_no_new_voter_but_lets_the_others_change(client):
    code = _new(client)
    secrets = [f"voter-number-{i:02d}-xxxxxxxxxxxx" for i in range(vote_store.MAX_BALLOTS)]
    for secret in secrets:
        assert _vote(client, code, secret, 0).status_code == 200
    late = _vote(client, code, "one-too-many-xxxxxxxxxxxxx", 1)
    assert (late.status_code, late.json()["detail"]["code"]) == (409, "vote_full")
    assert _vote(client, code, secrets[0], 1).json()["mine"] == 1


def test_one_browser_cannot_go_on_changing_for_ever(client):
    code = _new(client)
    for i in range(vote_store.MAX_CHANGES + 1):
        assert _vote(client, code, KABIR, i % 2).status_code == 200
    # The same tap again changes nothing, so it is not refused.
    assert _vote(client, code, KABIR, vote_store.MAX_CHANGES % 2).status_code == 200
    refused = _vote(client, code, KABIR, 2)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        409,
        "too_many_changes",
    )
    assert _see(client, code, KABIR).json()["mine"] == vote_store.MAX_CHANGES % 2


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer short"},
        {"Authorization": "Bearer " + "x" * 65},
        {"Authorization": "Basic " + "x" * 30},
        {"Authorization": "Bearer has spaces in it, and more"},
    ],
)
def test_a_vote_needs_a_browser_that_can_be_told_apart(client, headers):
    code = _new(client)
    answers = [
        client.post("/api/vote", headers=headers, json={"quests": _plans()}),
        client.post(f"/api/vote/{code}/ballot", headers=headers, json={"choice": 0}),
        client.post(f"/api/vote/{code}/close", headers=headers, json={"choice": 0}),
    ]
    assert [answer.status_code for answer in answers] == [401, 401, 401]


# ── Two at once ──


def test_ballots_at_the_same_moment_all_count(client, store):
    """Another phone's vote lands between the read and the write."""
    if store.backend != "firestore":
        pytest.skip("SQLite reads and writes under one lock")
    code = _new(client)
    others = [(MEERA, 1), (RAVI, 1)]

    def another_phone_votes() -> None:
        if others:
            vote_store.cast_ballot(code, *others.pop())

    store.fake.after_read = another_phone_votes
    assert _vote(client, code, KABIR, 0).status_code == 200
    seen = _see(client, code, KABIR).json()
    assert [r["votes"] for r in seen["results"]] == [1, 2, 0]


def test_a_vote_that_never_gets_a_turn_says_so(client, store):
    if store.backend != "firestore":
        pytest.skip("SQLite reads and writes under one lock")
    code = _new(client)
    key = (vote_store.VOTES_COLLECTION, code)
    store.fake.after_read = lambda: store.fake.touch(key)
    answer = _vote(client, code, KABIR, 0)
    assert (answer.status_code, answer.json()["detail"]["code"]) == (503, "vote_busy")


def test_a_vote_deleted_while_someone_votes_is_gone(client, store):
    if store.backend != "firestore":
        pytest.skip("SQLite reads and writes under one lock")
    code = _new(client)
    store.fake.after_read = lambda: vote_store.delete_vote(code)
    assert _vote(client, code, KABIR, 0).status_code == 404


# ── Ending ──


def test_it_closes_at_its_time_and_then_everyone_sees_the_result(client, clock):
    code = _new(client)
    _vote(client, code, KABIR, 1, "Kabir")
    _vote(client, code, MEERA, 1)
    _vote(client, code, RAVI, 2)
    clock.value = CLOSES - timedelta(seconds=1)
    assert _see(client, code).json()["closed"] is False
    clock.value = CLOSES
    seen = _see(client, code).json()
    assert (seen["closed"], seen["winner"], seen["votes"]) == (True, 1, 3)
    assert seen["ended_early"] is False
    assert seen["results"][1] == {"votes": 2, "names": ["Kabir"]}


def test_a_closed_vote_takes_no_more_votes(client, clock):
    code = _new(client)
    _vote(client, code, KABIR, 1)
    clock.value = CLOSES
    for secret in (KABIR, MEERA):
        answer = _vote(client, code, secret, 0)
        assert (answer.status_code, answer.json()["detail"]["code"]) == (409, "vote_closed")
    assert _see(client, code).json()["winner"] == 1


def test_a_tie_goes_to_the_plan_that_got_there_first(client, clock):
    code = _new(client)
    # The third plan has its two votes before the second has its own.
    for secret, choice in ((KABIR, 1), (MEERA, 2), (RAVI, 2), (ASHA, 1)):
        clock.value += timedelta(minutes=1)
        _vote(client, code, secret, choice)
    clock.value = CLOSES
    assert _see(client, code).json()["winner"] == 2


def test_adding_a_name_later_does_not_lose_a_tie(client, clock):
    code = _new(client)
    _vote(client, code, KABIR, 2)
    clock.value += timedelta(minutes=1)
    _vote(client, code, MEERA, 1)
    clock.value += timedelta(minutes=1)
    _vote(client, code, KABIR, 2, "Kabir")
    clock.value = CLOSES
    assert _see(client, code).json()["winner"] == 2


def test_with_no_votes_the_first_plan_wins(client, clock):
    code = _new(client)
    clock.value = CLOSES
    seen = _see(client, code).json()
    assert (seen["winner"], seen["votes"]) == (0, 0)


def test_the_maker_can_end_it_on_any_plan(client):
    code = _new(client)
    _vote(client, code, KABIR, 1)
    seen = _close(client, code, ASHA, 0).json()
    assert (seen["closed"], seen["ended_early"], seen["winner"]) == (True, True, 0)
    # Everybody sees the same.
    assert _see(client, code, KABIR).json()["winner"] == 0
    assert _vote(client, code, KABIR, 2).status_code == 409


def test_ending_it_twice_on_the_same_plan_is_fine_and_on_another_is_not(client):
    code = _new(client)
    _close(client, code, ASHA, 0)
    assert _close(client, code, ASHA, 0).status_code == 200
    assert _close(client, code, ASHA, 1).status_code == 409
    assert _see(client, code).json()["winner"] == 0


def test_a_vote_that_ran_out_cannot_be_ended_otherwise(client, clock):
    code = _new(client)
    _vote(client, code, KABIR, 1)
    clock.value = CLOSES
    assert _close(client, code, ASHA, 0).status_code == 409
    assert _see(client, code).json()["winner"] == 1


def test_only_its_maker_can_end_it(client):
    code = _new(client)
    _vote(client, code, KABIR, 1)
    answer = _close(client, code, KABIR, 1)
    assert (answer.status_code, answer.json()["detail"]["code"]) == (403, "not_yours")
    assert _see(client, code).json()["closed"] is False


def test_being_the_maker_of_one_vote_means_nothing_in_another(client):
    _new(client, secret=ASHA)
    code = _new(client, _plans("One", "Two"), secret=KABIR)
    assert _see(client, code, ASHA).json()["maker"] is False
    assert _close(client, code, ASHA, 0).status_code == 403


def test_a_plan_taken_down_cannot_win(client, clock):
    code = _new(client)
    plans = _see(client, code).json()["plans"]
    for secret, choice in ((KABIR, 1), (MEERA, 1), (RAVI, 2)):
        _vote(client, code, secret, choice)
    quest_store.delete_quest(plans[1]["id"])
    clock.value = CLOSES
    seen = _see(client, code).json()
    assert seen["plans"][1]["quest"] is None
    assert seen["winner"] == 2
    for plan in (plans[0], plans[2]):
        quest_store.delete_quest(plan["id"])
    assert _see(client, code).json()["winner"] is None


# ── What is kept, and for how long ──


def test_nothing_that_says_who_voted_is_stored(client, store):
    code = _new(client)
    client.post(
        f"/api/vote/{code}/ballot",
        headers={**_as(KABIR), "X-Forwarded-For": "203.0.113.77", "User-Agent": "KabirsPhone"},
        json={"choice": 1, "name": "Kabir", "phone": "+91 99999 88888"},
    )
    stored = store.dump()
    assert "Kabir" in stored
    for never in (KABIR, ASHA, "203.0.113.77", "KabirsPhone", "99999"):
        assert never not in stored


def test_the_same_browser_cannot_be_matched_between_votes(client):
    codes = [_new(client), _new(client, _plans("One", "Two"))]
    for code in codes:
        _vote(client, code, KABIR, 0)
    first, second = (vote_store.get_vote(code) for code in codes)
    assert set(first.ballots).isdisjoint(second.ballots)
    assert first.maker != second.maker


def test_a_vote_is_gone_thirty_days_after_it_closed(client, clock):
    code = _new(client)
    clock.value = CLOSES + timedelta(days=30) - timedelta(seconds=1)
    assert _see(client, code).status_code == 200
    clock.value = CLOSES + timedelta(days=30)
    for answer in (
        _see(client, code),
        _vote(client, code, KABIR, 0),
        _close(client, code, ASHA, 0),
    ):
        assert (answer.status_code, answer.json()["detail"]["code"]) == (404, "vote_not_found")


def test_the_thirty_days_start_when_its_maker_ends_it(client, clock):
    code = _new(client, closes_at=NOON + timedelta(days=10))
    _close(client, code, ASHA, 0)
    clock.value = NOON + timedelta(days=30)
    assert _see(client, code).status_code == 404


def test_old_votes_are_deleted_when_a_new_one_is_made(client, clock, store):
    code = _new(client)
    _vote(client, code, KABIR, 0, "Kabir")
    clock.value = CLOSES + timedelta(days=30)
    still_open = _new(client, _plans("One", "Two"), closes_at=clock.value + timedelta(hours=4))
    if store.backend == "firestore":
        assert (vote_store.VOTES_COLLECTION, code) not in store.fake.docs
    else:
        assert vote_store._sqlite_get(code) is None
    assert _see(client, still_open).status_code == 200


def test_a_new_vote_is_made_even_when_the_old_ones_will_not_go(client, monkeypatch, caplog):
    def refuse():
        raise RuntimeError("no deleting today")

    monkeypatch.setattr("vote_store._firestore_sweep", refuse)
    monkeypatch.setattr("vote_store._sqlite_sweep", refuse)
    with caplog.at_level(logging.WARNING):
        assert _start(client).status_code == 200
    assert "vote_sweep_failed err_type=RuntimeError" in caplog.text


def test_a_vote_can_be_deleted_for_someone_who_asks(client):
    code = _new(client)
    _vote(client, code, KABIR, 0, "Kabir")
    plan = _see(client, code).json()["plans"][0]
    vote_store.delete_vote(code)
    assert _see(client, code).status_code == 404
    # Its plans have links of their own.
    assert client.get(f"/api/quest/stored/{plan['id']}").status_code == 200


# ── The answers themselves ──


def test_answers_are_never_kept_by_anything_on_the_way(client):
    code = _new(client)
    answers = [
        _see(client, code),
        _vote(client, code, KABIR, 0),
        _close(client, code, ASHA, 0),
        _see(client, "zzzz9999"),
    ]
    assert {answer.headers["cache-control"] for answer in answers} == {"no-store"}


def test_the_light_answer_leaves_the_plans_out(client):
    code = _new(client)
    light = _see(client, code, plans=0).json()
    full = _see(client, code).json()
    full.pop("plans")
    assert light == full


@pytest.mark.parametrize("code", ["zzzz9999", "no", "UPPER123", "a" * 17])
def test_a_link_to_no_vote(client, code):
    assert _see(client, code).status_code in (404, 422)


def test_a_failing_store_says_try_again_and_logs_no_names(client, monkeypatch, caplog):
    code = _new(client)

    def broken(*args, **kwargs):
        raise RuntimeError("could not write Kabir")

    monkeypatch.setattr("vote_store.cast_ballot", broken)
    with caplog.at_level(logging.WARNING):
        answer = _vote(client, code, KABIR, 0, "Kabir")
    assert (answer.status_code, answer.json()["detail"]["code"]) == (503, "vote_unavailable")
    assert "err_type=RuntimeError" in caplog.text
    assert "Kabir" not in caplog.text


def test_a_page_cannot_say_when_its_vote_was_cast(client):
    code = _new(client)
    answer = client.post(
        f"/api/vote/{code}/ballot",
        headers=_as(KABIR),
        json={"choice": 0, "at": "2020-01-01T00:00:00Z", "changes": -100},
    )
    assert answer.status_code == 200
    ballot = vote_store.get_vote(code).ballot_of(KABIR)
    assert (ballot.at, ballot.changes) == (NOON, 0)


def test_days_survive_the_store(client):
    code = _new(client)
    assert vote_store.get_vote(code).day == date(2026, 12, 25)


# ── Limits by address ──


@pytest.fixture
def limits_on(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            rate_limit_per_minute=60,
            suggest_rate_limit_per_minute=120,
        ),
    )
    monkeypatch.setattr(rate_limit, "_limiters", {})
    now = SimpleNamespace(value=1_000.0)
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now.value)
    return now


@pytest.mark.parametrize(
    "method, path, ceiling",
    [
        ("POST", "/api/vote", 10),
        ("POST", "/api/vote/abcd2345/ballot", 60),
        ("POST", "/api/vote/abcd2345/close", 60),
        ("GET", "/api/vote/abcd2345", 120),
    ],
)
def test_each_route_has_a_ceiling_for_one_address(client, limits_on, method, path, ceiling):
    codes = [client.request(method, path).status_code for _ in range(ceiling + 1)]
    assert 429 not in codes[:-1]
    assert codes[-1] == 429


def test_looking_does_not_use_up_voting(client, limits_on):
    for _ in range(121):
        client.get("/api/vote/abcd2345")
    assert client.post("/api/vote/abcd2345/ballot").status_code == 401


def test_one_address_can_start_thirty_votes_an_hour(client, limits_on):
    codes = []
    for _ in range(31):
        codes.append(client.post("/api/vote").status_code)
        limits_on.value += 61
    assert codes == [401] * 30 + [429]
