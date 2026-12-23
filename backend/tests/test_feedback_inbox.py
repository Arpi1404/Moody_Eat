"""Tests for the private feedback inbox: who gets in, what they see, and what
they can delete."""

import hashlib
import logging
import re
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import feedback_routes
import feedback_store
import rate_limit
from config import get_settings
from curated_quests import CURATED_CITIES
from main import app
from models import QuestFeedback
from scripts.feedback_key import main as key_script

QUEST_ID = "11111111-1111-4111-8111-111111111111"
MESSAGE = "Secret words nobody else should read."
STRANGER = "ChIJ-3cMy7oWrjsRu8up6eYKXaI"
CALLER = "203.0.113.7"
OTHER = "198.51.100.23"


class _Snapshot:
    def __init__(self, data):
        self._data = data
        self.exists = data is not None

    def to_dict(self):
        return dict(self._data or {})


class _Document:
    def __init__(self, docs, key):
        self._docs, self._key = docs, key

    def get(self):
        return _Snapshot(self._docs.get(self._key))

    def set(self, data):
        self._docs[self._key] = dict(data)

    def delete(self):
        self._docs.pop(self._key, None)


class _Query:
    def __init__(self, docs, field=None, descending=False, cap=None):
        self._docs, self._field, self._descending, self._cap = docs, field, descending, cap

    def order_by(self, field, direction="ASCENDING"):
        return _Query(self._docs, field, direction == "DESCENDING", self._cap)

    def limit(self, count):
        return _Query(self._docs, self._field, self._descending, count)

    def stream(self):
        docs = list(self._docs.values())
        if self._field:
            docs = [d for d in docs if self._field in d]
            docs.sort(key=lambda d: d[self._field], reverse=self._descending)
        if self._cap is not None:
            docs = docs[: self._cap]
        self.streamed = len(docs)
        return [_Snapshot(d) for d in docs]


class _Collection(_Query):
    def document(self, key):
        return _Document(self._docs, key)


class _FakeFirestore:
    def __init__(self):
        self.collections = {}
        self.broken = False

    def collection(self, name):
        if self.broken:
            raise RuntimeError(f"unreachable, the record said {MESSAGE}")
        return _Collection(self.collections.setdefault(name, {}))


@pytest.fixture(autouse=True, params=["sqlite", "firestore"])
def store(request, tmp_path, monkeypatch):
    monkeypatch.setenv("QUEST_STORE_BACKEND", request.param)
    monkeypatch.setenv("QUEST_DB_PATH", str(tmp_path / "quests.db"))
    fake = _FakeFirestore()
    monkeypatch.setattr("quest_store.firestore_client", lambda: fake)
    fake.backend = request.param
    return fake


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(rate_limit_enabled=False, rate_limit_per_minute=0),
    )


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _set_hash(monkeypatch, value: str) -> None:
    monkeypatch.setenv("FEEDBACK_INBOX_KEY_HASH", value)
    get_settings.cache_clear()


@pytest.fixture
def key(monkeypatch) -> str:
    secret = "k-" + uuid.uuid4().hex
    _set_hash(monkeypatch, _hash(secret))
    yield secret
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _auth(secret: str) -> dict:
    return {"Authorization": f"Bearer {secret}"}


def _catalogue_quest():
    return CURATED_CITIES[0].quests[0]


def _save(rating=4, message="", feedback_id=None, quest_id=QUEST_ID, place_ids=(STRANGER,), **more):
    feedback_id = feedback_id or str(uuid.uuid4())
    feedback_store.save_feedback(
        QuestFeedback(
            feedback_id=feedback_id,
            rating=rating,
            message=message,
            quest_id=quest_id,
            occasion=more.pop("occasion", "date"),
            budget=more.pop("budget", "mid"),
            quest_origin=more.pop("quest_origin", "generated"),
            place_ids=list(place_ids),
            visited=more.pop("visited", False),
        )
    )
    return feedback_id


def _raw(store, feedback_id, **changes):
    """Overwrite stored fields directly, to make an odd record."""
    if store.backend == "firestore":
        doc = store.collections[feedback_store.FEEDBACK_COLLECTION][feedback_id]
        doc.update(changes)
        return
    import json
    from contextlib import closing

    with closing(feedback_store.quest_store._connect()) as conn, conn:
        for field, value in changes.items():
            if field == "place_ids":
                value = json.dumps(value)
            conn.execute(
                f"UPDATE quest_feedback SET {field} = ? WHERE feedback_id = ?",
                (value, feedback_id),
            )


def _count() -> int:
    return len(feedback_store.load_feedback())


def _inbox(client, key):
    return client.get("/api/feedback/inbox", headers=_auth(key))


# ── Getting in ──


def _refusals(secret: str) -> list:
    return [
        None,
        "",
        "Bearer",
        "Bearer ",
        f"Basic {secret}",
        secret,
        "Bearer wrong-key",
        f"Bearer {secret}x",
        f"Bearer {_hash(secret)}",
        f"Bearer {secret.upper()}",
    ]


def _both(client, headers):
    gone = "/api/feedback/inbox/" + str(uuid.uuid4())
    return [
        client.get("/api/feedback/inbox", headers=headers),
        client.delete(gone, headers=headers),
    ]


def _assert_refused(res):
    assert res.status_code == 401
    assert res.json() == {
        "detail": {
            "code": "bad_key",
            "message": "This link doesn't work. It may have been replaced with a new one.",
        }
    }
    assert res.headers["www-authenticate"] == "Bearer"
    assert res.headers["cache-control"] == "no-store"


def test_anything_but_the_right_key_is_refused_alike(client, key):
    saved = _save(message=MESSAGE)
    for header in _refusals(key):
        headers = {} if header is None else {"Authorization": header}
        for res in _both(client, headers):
            _assert_refused(res)
        res = client.delete(f"/api/feedback/inbox/{saved}", headers=headers)
        _assert_refused(res)
    assert _count() == 1


@pytest.mark.parametrize(
    "configured",
    ["", "   ", "not-a-hash", "a" * 63, "a" * 65, "g" * 64],
)
def test_without_a_usable_hash_nobody_gets_in(client, monkeypatch, configured):
    _set_hash(monkeypatch, configured)
    saved = _save()
    for header in [None, "Bearer ", "Bearer", "Bearer x", f"Bearer {configured}", f"Bearer {'a' * 64}"]:
        headers = {} if header is None else {"Authorization": header}
        _assert_refused(client.get("/api/feedback/inbox", headers=headers))
        _assert_refused(client.delete(f"/api/feedback/inbox/{saved}", headers=headers))
    assert _count() == 1


def test_the_hash_itself_is_not_a_key(client, monkeypatch):
    # Someone who reads the setting must not be able to walk in with it.
    secret = "k-" + uuid.uuid4().hex
    _set_hash(monkeypatch, _hash(secret))
    for res in _both(client, _auth(_hash(secret))):
        _assert_refused(res)
    assert _inbox(client, secret).status_code == 200


def test_a_hash_in_capitals_or_with_spaces_works(client, monkeypatch):
    secret = "k-" + uuid.uuid4().hex
    _set_hash(monkeypatch, f"  {_hash(secret).upper()}\n")
    assert _inbox(client, secret).status_code == 200


def test_keys_are_compared_in_constant_time(client, key, monkeypatch):
    compared = []
    real = feedback_routes.hmac.compare_digest
    monkeypatch.setattr(
        feedback_routes.hmac,
        "compare_digest",
        lambda a, b: compared.append((a, b)) or real(a, b),
    )
    assert _inbox(client, key).status_code == 200
    assert _inbox(client, key + "x").status_code == 401
    assert len(compared) == 2


# ── What the owner sees ──


def test_an_empty_inbox(client, key):
    res = _inbox(client, key)
    assert res.status_code == 200
    assert res.json() == {
        "total": 0,
        "average": None,
        "by_rating": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
        "with_message": 0,
        "visited": 0,
        "more": False,
        "entries": [],
        "reports": [],
        "reports_more": False,
    }


def test_newest_first_with_a_summary(client, key, monkeypatch):
    times = iter(f"2026-12-0{n}T10:00:00+00:00" for n in range(1, 5))
    monkeypatch.setattr(feedback_store.quest_store, "_now_iso", lambda: next(times))
    first = _save(rating=5, message="Lovely")
    _save(rating=2)
    _save(rating=1, message="Too far")
    last = _save(rating=5)

    body = _inbox(client, key).json()
    assert [e["rating"] for e in body["entries"]] == [5, 1, 2, 5]
    assert body["entries"][0]["feedback_id"] == last
    assert body["entries"][-1]["feedback_id"] == first
    assert body["total"] == 4
    assert body["average"] == 3.25
    assert body["by_rating"] == {"1": 1, "2": 1, "3": 0, "4": 0, "5": 2}
    assert body["with_message"] == 2
    assert body["more"] is False
    entry = body["entries"][2]
    assert set(entry) == {
        "feedback_id", "created_at", "updated_at", "rating", "message", "quest_id",
        "occasion", "budget", "quest_origin", "quest_title", "visited", "places",
    }
    assert entry["occasion"] == "date" and entry["budget"] == "mid"
    assert entry["quest_origin"] == "generated"


def test_a_catalogue_quest_has_its_title_and_place_names(client, key):
    quest = _catalogue_quest()
    ids = [stop.place.provider_id for stop in quest.stops]
    _save(quest_id=str(quest.id), place_ids=[*ids, STRANGER])
    [entry] = _inbox(client, key).json()["entries"]
    assert entry["quest_title"] == quest.title
    names = [p["name"] for p in entry["places"]]
    assert names == [stop.place.name for stop in quest.stops] + [None]
    assert [p["place_id"] for p in entry["places"]] == [*ids, STRANGER]


def test_a_swapped_in_place_has_no_name(client, key):
    quest = _catalogue_quest()
    ids = [stop.place.provider_id for stop in quest.stops]
    _save(quest_id=str(quest.id), place_ids=[ids[0], STRANGER, *ids[2:]])
    [entry] = _inbox(client, key).json()["entries"]
    assert entry["places"][0]["name"] == quest.stops[0].place.name
    assert entry["places"][1] == {"place_id": STRANGER, "name": None}


def test_other_quests_have_no_title_and_no_names(client, key):
    _save(quest_id=QUEST_ID, place_ids=[STRANGER])
    [entry] = _inbox(client, key).json()["entries"]
    assert entry["quest_title"] is None
    assert entry["places"] == [{"place_id": STRANGER, "name": None}]


def test_google_is_never_called(client, key, monkeypatch):
    import httpx

    def refuse(*args, **kwargs):
        raise AssertionError("the inbox must not use the network")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)
    _save(quest_id=str(_catalogue_quest().id))
    assert _inbox(client, key).status_code == 200


def test_one_odd_record_does_not_break_the_page(client, key, store):
    _save(rating=5, message="Fine")
    odd = _save(rating=3, message="Odd")
    broken = _save(rating=2, message="Broken")
    _raw(store, odd, quest_id="not-a-uuid", occasion="", place_ids=[])
    if store.backend == "firestore":
        _raw(store, odd, place_ids="oops", quest_origin=7, message=None, budget=None)
        _raw(store, broken, rating="five")
    else:
        _raw(store, broken, rating=99)
    body = _inbox(client, key).json()
    # The record with no usable rating is left out; the rest is shown.
    assert body["total"] == 2
    shown = {e["feedback_id"]: e for e in body["entries"]}
    assert broken not in shown
    assert shown[odd]["quest_title"] is None
    assert shown[odd]["places"] == []


def test_more_than_the_limit_says_so(client, key, monkeypatch):
    monkeypatch.setattr(feedback_routes, "INBOX_LIMIT", 3)
    for rating in (1, 2, 3, 4):
        _save(rating=rating)
    body = _inbox(client, key).json()
    assert body["more"] is True
    assert len(body["entries"]) == 3 and body["total"] == 3
    # Exactly the limit is not "more".
    feedback_store.delete_feedback(feedback_store.load_feedback()[-1]["feedback_id"])
    assert _inbox(client, key).json()["more"] is False


def test_the_store_is_asked_for_only_that_many(client, key, monkeypatch):
    asked = []
    real = feedback_store.load_feedback
    monkeypatch.setattr(
        feedback_store, "load_feedback", lambda limit=None: asked.append(limit) or real(limit)
    )
    _save()
    _inbox(client, key)
    assert asked == [feedback_routes.INBOX_LIMIT + 1] == [501]


def test_a_limit_reads_only_that_many_records(monkeypatch):
    times = iter(f"2026-12-0{n}T10:00:00+00:00" for n in range(1, 6))
    monkeypatch.setattr(feedback_store.quest_store, "_now_iso", lambda: next(times))
    for rating in (1, 2, 3, 4, 5):
        _save(rating=rating)
    assert [r["rating"] for r in feedback_store.load_feedback(2)] == [5, 4]
    assert len(feedback_store.load_feedback()) == 5


# ── Deleting ──


def test_delete_removes_one_entry(client, key):
    keep, drop = _save(rating=5), _save(rating=1)
    res = client.delete(f"/api/feedback/inbox/{drop}", headers=_auth(key))
    assert res.status_code == 204 and res.content == b""
    assert [e["feedback_id"] for e in _inbox(client, key).json()["entries"]] == [keep]


def test_deleting_twice_is_not_an_error(client, key):
    drop = _save()
    for _ in range(2):
        res = client.delete(f"/api/feedback/inbox/{drop}", headers=_auth(key))
        assert res.status_code == 204
    assert _count() == 0


def test_a_bad_id_is_a_422(client, key):
    saved = _save()
    for bad in ["nope", "123", "x" * 40, str(uuid.uuid4()) + "0"]:
        res = client.delete(f"/api/feedback/inbox/{bad}", headers=_auth(key))
        assert res.status_code == 422, bad
        assert res.headers["cache-control"] == "no-store"
    assert _count() == 1 and saved


def test_the_store_says_whether_it_deleted(store):
    saved = _save()
    assert feedback_store.delete_feedback(saved) is True
    assert feedback_store.delete_feedback(saved) is False


# ── Caching, failures, logs ──


def test_every_answer_is_no_store(client, key):
    saved = _save()
    assert _inbox(client, key).headers["cache-control"] == "no-store"
    assert _inbox(client, "wrong").headers["cache-control"] == "no-store"
    res = client.delete(f"/api/feedback/inbox/{saved}", headers=_auth(key))
    assert res.headers["cache-control"] == "no-store"
    assert res.headers.get_list("cache-control") == ["no-store"]


def test_a_store_failure_is_a_503_that_logs_only_the_error_class(client, key, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    def broken(*args, **kwargs):
        raise RuntimeError(f"disk said {MESSAGE}")

    monkeypatch.setattr(feedback_store, "load_feedback", broken)
    monkeypatch.setattr(feedback_store, "delete_feedback", broken)
    for res in (
        _inbox(client, key),
        client.delete(f"/api/feedback/inbox/{uuid.uuid4()}", headers=_auth(key)),
    ):
        assert res.status_code == 503
        assert res.json()["detail"]["code"] == "unavailable"
        assert res.headers["cache-control"] == "no-store"
        assert MESSAGE not in res.text
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "RuntimeError" in logged
    assert MESSAGE not in logged and key not in logged


def test_neither_the_key_nor_a_message_is_logged(client, key, caplog):
    caplog.set_level(logging.DEBUG)
    saved = _save(message=MESSAGE)
    assert MESSAGE in _inbox(client, key).text
    _inbox(client, key + "x")
    client.delete(f"/api/feedback/inbox/{saved}", headers=_auth(key))
    ours = " ".join(
        r.getMessage() + repr(r.args) for r in caplog.records if not r.name.startswith("httpx")
    )
    assert key not in ours and _hash(key) not in ours and MESSAGE not in ours


def test_the_key_is_not_sent_back(client, key):
    _save()
    for res in (_inbox(client, key), _inbox(client, key + "x")):
        assert key not in res.text and _hash(key) not in res.text
        assert key not in str(res.headers)


# ── Rate limits ──


@pytest.fixture
def limited(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True, rate_limit_per_minute=60, suggest_rate_limit_per_minute=120
        ),
    )
    monkeypatch.setattr(rate_limit, "_limiters", {})


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(value=1_000.0)
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now.value)
    return now


def _get(client, secret, forwarded=CALLER):
    return client.get(
        "/api/feedback/inbox", headers={**_auth(secret), "X-Forwarded-For": forwarded}
    )


def test_the_eleventh_wrong_key_is_told_to_wait_and_the_right_one_still_works(
    client, key, limited, clock
):
    assert [_get(client, "wrong").status_code for _ in range(10)] == [401] * 10
    res = _get(client, "wrong")
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "too_many"
    assert res.json()["retry_after_seconds"] == 600
    assert res.headers["cache-control"] == "no-store"
    # A working key is never refused for wrong ones.
    assert _get(client, key).status_code == 200
    assert _get(client, "wrong").status_code == 429
    # Another caller is unaffected.
    assert _get(client, "wrong", OTHER).status_code == 401
    clock.value += 601
    assert _get(client, "wrong").status_code == 401


def test_wrong_inbox_keys_do_not_count_against_creator_keys(client, key, limited):
    for _ in range(11):
        _get(client, "wrong")
    res = client.get(
        "/api/creator/me", headers={**_auth("a.b"), "X-Forwarded-For": CALLER}
    )
    assert res.status_code == 401


def test_the_inbox_has_its_own_60_a_minute(client, key, limited):
    codes = [_get(client, key).status_code for _ in range(61)]
    assert codes == [200] * 60 + [429]
    assert client.get(
        "/api/feedback/inbox", headers={**_auth(key), "X-Forwarded-For": CALLER}
    ).headers["cache-control"] == "no-store"


def test_the_inbox_and_visitor_feedback_have_separate_buckets():
    assert rate_limit._bucket_for("GET", "/api/feedback/inbox") == "feedback_inbox"
    assert rate_limit._bucket_for("DELETE", f"/api/feedback/inbox/{uuid.uuid4()}") == "feedback_inbox"
    assert rate_limit._bucket_for("POST", "/api/quest/feedback") == "feedback"


def test_visitor_feedback_keeps_its_allowance(client, limited):
    body = {
        "feedback_id": str(uuid.uuid4()),
        "rating": 4,
        "quest_id": QUEST_ID,
        "occasion": "date",
        "budget": "mid",
    }
    headers = {"X-Forwarded-For": CALLER}
    for _ in range(60):
        client.get("/api/feedback/inbox", headers=headers)
    assert client.post("/api/quest/feedback", json=body, headers=headers).status_code == 204


# ── The key script ──


def test_the_key_script_prints_a_key_and_its_hash(capsys, client, monkeypatch):
    assert key_script([]) == 0
    out = capsys.readouterr().out
    secret = re.search(r"https://www\.moodyeat\.in/inbox#k=(\S+)", out).group(1)
    printed = re.findall(r"FEEDBACK_INBOX_KEY_HASH=([0-9a-f]{64})", out)
    assert len(printed) == 2 and len(set(printed)) == 1
    assert printed[0] == _hash(secret)
    assert "gcloud run services update moodyeat-api --region asia-south1 --update-env-vars " in out
    assert out.count(secret) == 1
    assert "only key" in out and "read and delete" in out

    # And the pair works against the server.
    _set_hash(monkeypatch, printed[0])
    try:
        assert _inbox(client, secret).status_code == 200
    finally:
        get_settings.cache_clear()


def test_the_key_script_makes_a_new_key_each_time_and_can_name_the_site(capsys):
    key_script(["--site", "http://localhost:5611/"])
    first = capsys.readouterr().out
    key_script([])
    second = capsys.readouterr().out
    assert "http://localhost:5611/inbox#k=" in first
    token = lambda text: re.search(r"#k=(\S+)", text).group(1)  # noqa: E731
    assert token(first) != token(second)


# ── After going ──


def _drop_field(store, feedback_id, field):
    """Make a record as an older version wrote it: without the field."""
    if store.backend == "firestore":
        del store.collections[feedback_store.FEEDBACK_COLLECTION][feedback_id][field]
        return
    # SQLite always has the column; an old row reads as its default, false.
    _raw(store, feedback_id, **{field: 0})


def test_entries_say_whether_they_came_after_going(client, key, store, monkeypatch):
    times = iter(f"2026-12-0{n}T10:00:00+00:00" for n in range(1, 5))
    monkeypatch.setattr(feedback_store.quest_store, "_now_iso", lambda: next(times))
    went = _save(rating=5, visited=True)
    plan = _save(rating=4)
    old = _save(rating=2, visited=True)
    _drop_field(store, old, "visited")
    _save(rating=1, visited=True)

    body = _inbox(client, key).json()
    assert [e["visited"] for e in body["entries"]] == [True, False, False, True]
    assert all(type(e["visited"]) is bool for e in body["entries"])
    assert body["visited"] == 2
    assert went and plan


def test_a_record_with_an_odd_visited_value_is_not_after_going(client, key, store):
    if store.backend != "firestore":
        pytest.skip("SQLite stores 0 or 1 only")
    ids = [_save(rating=3, visited=True) for _ in range(3)]
    for feedback_id, odd in zip(ids, ["true", 1, None]):
        _raw(store, feedback_id, visited=odd)
    body = _inbox(client, key).json()
    assert [e["visited"] for e in body["entries"]] == [False, False, False]
    assert body["visited"] == 0
