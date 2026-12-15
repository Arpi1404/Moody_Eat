"""Tests for quest feedback: what a rating and a message leave behind."""

import logging
import os
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import feedback_store
from main import app
import sqlite3
import threading
from contextlib import closing

from scripts.feedback_report import format_entry, summarize

# Real-shaped Google place ids (27 URL-safe characters).
TRUFFLES = "ChIJ-3cMy7oWrjsRu8up6eYKXaI"
CHIANTI = "ChIJYyvzFKUWrjsRQxHn48rD5T8"
MAFFEI = "ChIJAQhx3hMVrjsR9xKKAqbages"

FEEDBACK_ID = "22222222-2222-4222-8222-222222222222"
QUEST_ID = "11111111-1111-4111-8111-111111111111"


class _FakeDocument:
    """The DocumentReference calls feedback_store makes."""

    def __init__(self, docs: dict[str, dict], key: str) -> None:
        self._docs = docs
        self._key = key

    def get(self):
        data = self._docs.get(self._key)
        return SimpleNamespace(exists=data is not None, to_dict=lambda: dict(data or {}))

    def set(self, data: dict) -> None:
        self._docs[self._key] = dict(data)


class _FakeCollection:
    def __init__(self, docs: dict[str, dict]) -> None:
        self._docs = docs

    def document(self, key: str) -> _FakeDocument:
        return _FakeDocument(self._docs, key)

    def stream(self):
        return [SimpleNamespace(to_dict=lambda doc=doc: dict(doc)) for doc in self._docs.values()]


class _FakeFirestore:
    def __init__(self) -> None:
        self.collections: dict[str, dict[str, dict]] = {}

    def collection(self, name: str) -> _FakeCollection:
        return _FakeCollection(self.collections.setdefault(name, {}))


@pytest.fixture(autouse=True, params=["sqlite", "firestore"])
def isolated_store(request, tmp_path, monkeypatch):
    """Every test runs against a throwaway SQLite file and against an
    in-memory stand-in for Firestore."""
    monkeypatch.setenv("QUEST_STORE_BACKEND", request.param)
    monkeypatch.setenv("QUEST_DB_PATH", str(tmp_path / "quests.db"))
    fake = _FakeFirestore()
    monkeypatch.setattr("quest_store.firestore_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(rate_limit_enabled=False, rate_limit_per_minute=0),
    )


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as c:
        yield c


def _feedback(**overrides) -> dict:
    feedback = {
        "feedback_id": FEEDBACK_ID,
        "rating": 4,
        "message": "The dessert place was lovely.",
        "quest_id": QUEST_ID,
        "occasion": "date",
        "budget": "mid",
        "quest_origin": "generated",
        "place_ids": [TRUFFLES, CHIANTI, MAFFEI],
    }
    feedback.update(overrides)
    return feedback


def _post(client: TestClient, **overrides):
    return client.post("/api/quest/feedback", json=_feedback(**overrides))


def test_feedback_is_stored(client: TestClient) -> None:
    res = _post(client)
    assert res.status_code == 204
    assert res.content == b""

    [entry] = feedback_store.load_feedback()
    assert entry["feedback_id"] == FEEDBACK_ID
    assert entry["rating"] == 4
    assert entry["message"] == "The dessert place was lovely."
    assert entry["quest_id"] == QUEST_ID
    assert entry["occasion"] == "date"
    assert entry["budget"] == "mid"
    assert entry["quest_origin"] == "generated"
    # In stop order, as sent.
    assert entry["place_ids"] == [TRUFFLES, CHIANTI, MAFFEI]
    assert entry["v"] == feedback_store.SCHEMA_VERSION == 2
    assert entry["visited"] is False
    assert entry["created_at"] and entry["updated_at"]


def test_a_rating_alone_is_enough(client: TestClient) -> None:
    payload = _feedback()
    for field in ("message", "quest_origin", "place_ids"):
        del payload[field]
    assert client.post("/api/quest/feedback", json=payload).status_code == 204
    [entry] = feedback_store.load_feedback()
    assert entry["message"] == ""
    assert entry["quest_origin"] is None
    assert entry["place_ids"] == []


def test_nothing_about_the_person_or_the_places_is_stored(client: TestClient) -> None:
    """The stored record is exactly this set of fields. Sending a title,
    coordinates or an IP address must not get them stored; adding a field to
    the record should be a deliberate change to this test."""
    res = _post(
        client,
        title="Anniversary in Indiranagar",
        lat=12.9716,
        lng=77.5946,
        created_by="Priya",
        ip="203.0.113.7",
        stops=[{"name": "Truffles"}],
    )
    assert res.status_code == 204

    [entry] = feedback_store.load_feedback()
    assert set(entry) == {
        "v",
        "feedback_id",
        "created_at",
        "updated_at",
        "rating",
        "message",
        "quest_id",
        "occasion",
        "budget",
        "quest_origin",
        "place_ids",
        "visited",
    }
    assert "Priya" not in repr(entry)
    assert "203.0.113.7" not in repr(entry)


def test_a_second_post_with_the_same_id_updates_in_place(client: TestClient, monkeypatch) -> None:
    times = iter(["2026-12-15T10:00:00+00:00", "2026-12-15T10:05:00+00:00"])
    monkeypatch.setattr("quest_store._now_iso", lambda: next(times))

    _post(client, rating=2, message="", place_ids=[TRUFFLES])
    _post(client, rating=5, message="Loved it.", place_ids=[CHIANTI, MAFFEI])

    [entry] = feedback_store.load_feedback()
    assert entry["rating"] == 5
    assert entry["message"] == "Loved it."
    assert entry["place_ids"] == [CHIANTI, MAFFEI]
    assert entry["created_at"] == "2026-12-15T10:00:00+00:00"
    assert entry["updated_at"] == "2026-12-15T10:05:00+00:00"


def test_a_different_id_is_a_second_record(client: TestClient) -> None:
    _post(client)
    _post(client, feedback_id=str(uuid.uuid4()), rating=1)
    assert sorted(e["rating"] for e in feedback_store.load_feedback()) == [1, 4]


def test_changing_only_the_rating_keeps_the_message_that_was_resent(client: TestClient) -> None:
    _post(client, rating=4, message="Great food.")
    _post(client, rating=5, message="Great food.")
    [entry] = feedback_store.load_feedback()
    assert (entry["rating"], entry["message"]) == (5, "Great food.")


def test_a_message_can_be_cleared(client: TestClient) -> None:
    _post(client, message="Not sure about the second stop.")
    _post(client, message="")
    [entry] = feedback_store.load_feedback()
    assert entry["message"] == ""


def test_the_message_is_tidied(client: TestClient) -> None:
    _post(client, message="  Too\nfar\tapart ‮ between​ stops \x07 ")
    [entry] = feedback_store.load_feedback()
    assert entry["message"] == "Too far apart between stops"


def test_a_message_of_500_characters_is_kept_and_501_is_refused(client: TestClient) -> None:
    assert _post(client, message="a" * 500).status_code == 204
    assert len(feedback_store.load_feedback()[0]["message"]) == 500

    other = str(uuid.uuid4())
    assert _post(client, feedback_id=other, message="a" * 501).status_code == 422
    assert len(feedback_store.load_feedback()) == 1


def test_the_limit_counts_the_tidied_text(client: TestClient) -> None:
    padded = "  " + "a" * 500 + "\n\n   "
    assert _post(client, message=padded).status_code == 204
    assert feedback_store.load_feedback()[0]["message"] == "a" * 500


def test_newest_comes_first(client: TestClient, monkeypatch) -> None:
    times = iter(["2026-12-15T10:00:00+00:00", "2026-12-15T11:00:00+00:00", "2026-12-15T12:00:00+00:00"])
    monkeypatch.setattr("quest_store._now_iso", lambda: next(times))
    ids = [str(uuid.uuid4()) for _ in range(3)]
    for index, feedback_id in enumerate(ids):
        _post(client, feedback_id=feedback_id, rating=index + 1)
    assert [e["feedback_id"] for e in feedback_store.load_feedback()] == ids[::-1]


@pytest.mark.parametrize("rating", [0, 6, 4.5, "4", True, None, -1, [4]])
def test_bad_ratings_are_rejected(client: TestClient, rating) -> None:
    assert _post(client, rating=rating).status_code == 422
    assert feedback_store.load_feedback() == []


def test_a_missing_rating_is_rejected(client: TestClient) -> None:
    payload = _feedback()
    del payload["rating"]
    assert client.post("/api/quest/feedback", json=payload).status_code == 422


@pytest.mark.parametrize(
    "overrides",
    [
        {"feedback_id": "not-a-uuid"},
        {"feedback_id": None},
        {"quest_id": "abc"},
        {"quest_id": None},
        {"occasion": "wedding"},
        {"budget": "free"},
        {"quest_origin": "stolen"},
        {"message": None},
        {"message": 5},
        {"place_ids": ["nimrah"]},
        {"place_ids": ["<script>alert(1)</script>"]},
        {"place_ids": [TRUFFLES] * 11},
        {"place_ids": TRUFFLES},
    ],
)
def test_invalid_feedback_is_rejected_and_not_stored(client: TestClient, overrides: dict) -> None:
    assert _post(client, **overrides).status_code == 422
    assert feedback_store.load_feedback() == []


def test_ten_places_are_accepted(client: TestClient) -> None:
    assert _post(client, place_ids=[TRUFFLES] * 10).status_code == 204


def test_oversized_feedback_is_rejected(client: TestClient) -> None:
    res = _post(client, padding="x" * 20_000)
    assert res.status_code == 413
    assert feedback_store.load_feedback() == []


def test_store_failure_is_a_503_and_the_message_is_not_logged(
    client: TestClient, monkeypatch, caplog
) -> None:
    secret = "my number is 5550100 please call"

    def broken(_feedback) -> None:
        raise RuntimeError(f"firestore is down for {secret}")

    monkeypatch.setattr("routes.save_feedback", broken)
    caplog.set_level(logging.DEBUG)
    res = _post(client, message=secret)
    assert res.status_code == 503
    assert "message" in res.json()["detail"]
    assert secret not in res.text

    lines = [r.getMessage() for r in caplog.records]
    assert any("quest_feedback_failed err_type=RuntimeError" in line for line in lines)
    assert not any(secret in line or "5550100" in line for line in lines)
    assert secret not in caplog.text


def test_a_refused_message_is_not_logged_either(client: TestClient, caplog) -> None:
    secret = "private words " * 50
    caplog.set_level(logging.DEBUG)
    assert _post(client, message=secret).status_code == 422
    assert "private words" not in caplog.text


def test_feedback_has_its_own_allowance(client: TestClient, monkeypatch) -> None:
    """A script is cut off after 20 a minute, and that does not spend the
    caller's allowance for searches."""
    import rate_limit

    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            rate_limit_per_minute=60,
            suggest_rate_limit_per_minute=120,
        ),
    )
    monkeypatch.setattr(rate_limit, "_limiters", {})

    statuses = [_post(client).status_code for _ in range(22)]
    assert statuses[:20] == [204] * 20
    assert statuses[20:] == [429, 429]

    # The search allowance is untouched: storing a quest is still allowed
    # (it fails validation, which is past the rate limiter).
    assert client.post("/api/quest/store", json={"title": "not a quest"}).status_code == 422
    # And the swap log has its own.
    assert client.post("/api/quest/swap-log", json={}).status_code == 422


def test_feedback_has_an_hourly_allowance_too(client: TestClient, monkeypatch) -> None:
    import rate_limit

    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            rate_limit_per_minute=60,
            suggest_rate_limit_per_minute=120,
        ),
    )
    monkeypatch.setattr(rate_limit, "_limiters", {})
    # Pretend each minute's allowance is fresh, so only the hour can refuse.
    minute = rate_limit._get_limiter("feedback", 20)
    statuses = []
    for _ in range(62):
        minute._hits.clear()
        statuses.append(_post(client).status_code)
    assert statuses[:60] == [204] * 60
    assert statuses[60:] == [429, 429]


# ── The report ───────────────────────────────────────────────────────────────


def _entry(rating: int, **overrides) -> dict:
    entry = {
        "feedback_id": str(uuid.uuid4()),
        "created_at": "2026-12-15T10:00:00+00:00",
        "updated_at": "2026-12-15T10:00:00+00:00",
        "rating": rating,
        "message": "",
        "quest_id": QUEST_ID,
        "occasion": "date",
        "budget": "mid",
        "quest_origin": "generated",
        "place_ids": [TRUFFLES],
    }
    entry.update(overrides)
    return entry


def test_report_summary() -> None:
    entries = [_entry(5, message="Great"), _entry(5), _entry(2, message="Too far"), _entry(1)]
    summary = summarize(entries)
    assert summary["total"] == 4
    assert summary["by_rating"] == {1: 1, 2: 1, 3: 0, 4: 0, 5: 2}
    assert summary["average"] == 3.25
    assert summary["with_message"] == 2

    low = summarize(entries, low_only=True)
    assert low["total"] == 2
    assert low["by_rating"][5] == 0
    assert low["average"] == 1.5

    assert summarize([])["average"] is None


def test_report_entry_shows_context_and_cleans_the_message() -> None:
    text = format_entry(_entry(2, message="Too\nfar\x1b[31m apart", place_ids=[TRUFFLES, CHIANTI]))
    assert "2/5" in text
    assert "date/mid/generated" in text
    assert QUEST_ID in text
    assert f"https://www.google.com/maps/place/?q=place_id:{TRUFFLES}" in text
    assert f"https://www.google.com/maps/place/?q=place_id:{CHIANTI}" in text
    assert "\x1b" not in text
    assert "Too far [31m apart" in text


# ── After going ──


def test_visited_is_stored_as_a_real_bool(client: TestClient) -> None:
    assert _post(client, visited=True).status_code == 204
    [entry] = feedback_store.load_feedback()
    assert entry["visited"] is True


def test_a_later_post_can_change_visited(client: TestClient) -> None:
    _post(client, visited=True)
    _post(client, visited=False)
    [entry] = feedback_store.load_feedback()
    assert entry["visited"] is False


@pytest.mark.parametrize("value", ["true", "false", 1, 0, None, "yes", [], {}])
def test_visited_must_be_a_real_bool(client: TestClient, value) -> None:
    assert _post(client, visited=value).status_code == 422
    assert feedback_store.load_feedback() == []


def test_a_record_written_before_visited_existed_reads_as_false(isolated_store) -> None:
    if os.environ["QUEST_STORE_BACKEND"] != "firestore":
        pytest.skip("firestore only")
    isolated_store.collections.setdefault(feedback_store.FEEDBACK_COLLECTION, {})[FEEDBACK_ID] = {
        "v": 1,
        "feedback_id": FEEDBACK_ID,
        "created_at": "2026-12-01T10:00:00+00:00",
        "updated_at": "2026-12-01T10:00:00+00:00",
        "rating": 3,
        "message": "",
        "quest_id": QUEST_ID,
        "occasion": "date",
        "budget": "mid",
        "quest_origin": None,
        "place_ids": [],
    }
    [entry] = feedback_store.load_feedback()
    assert entry["visited"] is False


_V1_TABLE = """
CREATE TABLE quest_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feedback_id TEXT NOT NULL UNIQUE,
    v INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    rating INTEGER NOT NULL,
    message TEXT NOT NULL,
    quest_id TEXT NOT NULL,
    occasion TEXT NOT NULL,
    budget TEXT NOT NULL,
    quest_origin TEXT,
    place_ids TEXT NOT NULL
)
"""


def _old_table() -> None:
    with closing(sqlite3.connect(feedback_store.quest_store._db_path())) as conn, conn:
        conn.execute(_V1_TABLE)
        conn.execute(
            "INSERT INTO quest_feedback (v, feedback_id, created_at, updated_at, rating,"
            " message, quest_id, occasion, budget, quest_origin, place_ids)"
            " VALUES (1, ?, '2026-12-01T10:00:00+00:00', '2026-12-01T10:00:00+00:00',"
            " 3, 'old words', ?, 'date', 'mid', NULL, '[]')",
            (FEEDBACK_ID, QUEST_ID),
        )


def test_a_table_from_the_earlier_version_gains_the_column_and_keeps_its_rows(client: TestClient) -> None:
    if os.environ["QUEST_STORE_BACKEND"] != "sqlite":
        pytest.skip("SQLite only")
    _old_table()
    [old] = feedback_store.load_feedback()
    assert old["message"] == "old words"
    assert old["visited"] is False
    assert _post(client, feedback_id="33333333-3333-4333-8333-333333333333", visited=True).status_code == 204
    entries = {e["feedback_id"]: e for e in feedback_store.load_feedback()}
    assert entries["33333333-3333-4333-8333-333333333333"]["visited"] is True
    assert entries[FEEDBACK_ID]["visited"] is False
    # An old row can be replaced too.
    assert _post(client, visited=True).status_code == 204
    assert {e["feedback_id"]: e["visited"] for e in feedback_store.load_feedback()}[FEEDBACK_ID] is True


def test_two_threads_upgrading_the_same_table_both_succeed() -> None:
    if os.environ["QUEST_STORE_BACKEND"] != "sqlite":
        pytest.skip("SQLite only")
    _old_table()
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def open_it() -> None:
        try:
            with closing(feedback_store.quest_store._connect()) as conn:
                barrier.wait()
                feedback_store._ensure_table(conn)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=open_it) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert feedback_store.load_feedback()[0]["visited"] is False


def test_the_lost_race_for_the_column_is_not_an_error() -> None:
    """A second connection adding the column between our check and our ALTER
    is the duplicate-column error, which is fine."""
    if os.environ["QUEST_STORE_BACKEND"] != "sqlite":
        pytest.skip("SQLite only")
    _old_table()
    with closing(feedback_store.quest_store._connect()) as conn:
        calls = {"n": 0}
        real = feedback_store._has_visited

        def late(c):
            calls["n"] += 1
            if calls["n"] == 1:
                return False  # the check, before the other thread's ALTER lands
            return real(c)

        feedback_store._has_visited = late
        try:
            with closing(sqlite3.connect(feedback_store.quest_store._db_path())) as other, other:
                other.execute("ALTER TABLE quest_feedback ADD COLUMN visited INTEGER NOT NULL DEFAULT 0")
            feedback_store._ensure_table(conn)
        finally:
            feedback_store._has_visited = real
        assert real(conn)


def test_summary_counts_after_going_and_old_entries_do_not_count() -> None:
    entries = [_entry(5, visited=True), _entry(2, visited=True), _entry(4), _entry(1)]
    assert summarize(entries)["visited"] == 2
    assert summarize(entries, low_only=True)["visited"] == 1
    assert summarize([])["visited"] == 0


def test_report_marks_entries_after_going() -> None:
    assert "after going" in format_entry(_entry(4, visited=True))
    assert "after going" not in format_entry(_entry(4))
    assert "after going" not in format_entry(_entry(4, visited=False))
