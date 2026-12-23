"""Reports of shared quests and creator pages: posting one, the inbox that lists
them, and taking down what they point at. Every test runs on both store
backends."""

import hashlib
import json
import logging
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import creator_store
import feedback_store
import quest_store
import report_store
from config import get_settings
from curated_quests import CURATED_CITIES
from main import app
from models import Quest, QuestFeedback
from tests.test_creator_pages import _Document, _Firestore, _Snapshot

MESSAGE = "Secret words nobody else should read."


class _ReportDocument(_Document):
    def set(self, data):
        self._docs[self._key] = dict(data)


class _Collection:
    """What the report store asks of a Firestore collection, with the creator
    and quest documents of the other stores."""

    def __init__(self, docs, name, field=None, descending=False, cap=None):
        self._docs, self._name = docs, name
        self._field, self._descending, self._cap = field, descending, cap

    def document(self, doc_id):
        return _ReportDocument(self._docs, (self._name, doc_id))

    def order_by(self, field, direction="ASCENDING"):
        return _Collection(self._docs, self._name, field, direction == "DESCENDING", self._cap)

    def limit(self, count):
        return _Collection(self._docs, self._name, self._field, self._descending, count)

    def stream(self):
        found = [(k[1], v) for k, v in list(self._docs.items()) if k[0] == self._name]
        if self._field:
            found.sort(key=lambda item: item[1][self._field], reverse=self._descending)
        if self._cap is not None:
            found = found[: self._cap]
        return [_Snapshot(doc_id, data) for doc_id, data in found]


class _ReportsFirestore(_Firestore):
    broken = False

    def collection(self, name):
        if self.broken:
            raise RuntimeError(f"unreachable, the record said {MESSAGE}")
        return _Collection(self.docs, name)


@pytest.fixture(autouse=True, params=["sqlite", "firestore"])
def store(request, tmp_path, monkeypatch):
    monkeypatch.setenv("QUEST_STORE_BACKEND", request.param)
    monkeypatch.setenv("QUEST_DB_PATH", str(tmp_path / "quests.db"))
    fake = _ReportsFirestore()
    monkeypatch.setattr("quest_store.firestore_client", lambda: fake)
    fake.backend = request.param
    return fake


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(rate_limit_enabled=False, rate_limit_per_minute=0),
    )


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def key(monkeypatch):
    secret = "k-" + uuid.uuid4().hex
    monkeypatch.setenv("FEEDBACK_INBOX_KEY_HASH", hashlib.sha256(secret.encode()).hexdigest())
    get_settings.cache_clear()
    yield secret
    get_settings.cache_clear()


def _auth(secret):
    return {"Authorization": f"Bearer {secret}"}


def _quest(title="Evening out") -> Quest:
    base = CURATED_CITIES[0].quests[0].model_dump()
    return Quest.model_validate({**base, "title": title})


def _body(**changes):
    body = {
        "report_id": str(uuid.uuid4()),
        "kind": "quest",
        "target": "abcd2345",
        "reason": "spam",
        "message": "",
    }
    body.update(changes)
    return body


def _post(client, body):
    return client.post("/api/report", json=body)


def _stored():
    return report_store.load_reports()


def _inbox(client, key):
    return client.get("/api/feedback/inbox", headers=_auth(key))


def _at(monkeypatch, moment):
    monkeypatch.setattr("quest_store._now_iso", lambda: moment)


# ── Posting ──


def test_a_valid_report_is_stored(client, monkeypatch):
    _at(monkeypatch, "2026-12-01T10:00:00+00:00")
    body = _body(kind="quest", reason="hateful", message="  Not  nice \n")
    assert _post(client, body).status_code == 204
    assert _stored() == [
        {
            "report_id": body["report_id"],
            "kind": "quest",
            "target": "abcd2345",
            "reason": "hateful",
            "message": "Not nice",
            "created_at": "2026-12-01T10:00:00+00:00",
            "taken_down_at": None,
        }
    ]


def test_a_page_handle_is_stored_lowercased(client):
    assert _post(client, _body(kind="page", target="Priya-Eats")).status_code == 204
    assert _stored()[0]["target"] == "priya-eats"


def test_the_same_report_id_keeps_one_report_and_its_first_time(client, monkeypatch):
    body = _body(reason="spam")
    _at(monkeypatch, "2026-12-01T10:00:00+00:00")
    _post(client, body)
    _at(monkeypatch, "2026-12-02T10:00:00+00:00")
    assert _post(client, {**body, "reason": "other", "message": "More"}).status_code == 204
    (only,) = _stored()
    assert (only["reason"], only["message"]) == ("other", "More")
    assert only["created_at"] == "2026-12-01T10:00:00+00:00"


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "comment"},
        {"kind": None},
        {"reason": "boring"},
        {"reason": 3},
        {"target": "AB"},
        {"target": "has space1"},
        {"target": "x" * 17},
        {"target": 12345678},
        {"kind": "page", "target": "a"},
        {"kind": "page", "target": "-bad-"},
        {"kind": "page", "target": "admin"},
        {"report_id": "not-a-uuid"},
        {"report_id": 5},
        {"message": "x" * 501},
        {"message": ["a"]},
    ],
)
def test_bad_reports_are_refused_without_echoing_input(client, changes, caplog):
    caplog.set_level(logging.DEBUG)
    body = _body(**changes)
    response = _post(client, body)
    assert response.status_code == 422
    assert response.json() == {"detail": {"message": "Invalid report."}}
    assert _stored() == []
    for value in changes.values():
        if isinstance(value, str) and len(value) > 3:
            assert value not in response.text
            assert value not in caplog.text


def test_missing_fields_and_bad_json_are_refused(client):
    for body in ({}, {"kind": "quest"}, [], "text"):
        assert _post(client, body).status_code == 422
    raw = client.post("/api/report", content=b"{nope", headers={"content-type": "application/json"})
    assert raw.status_code == 422
    assert raw.json() == {"detail": {"message": "Invalid report."}}


def test_unknown_fields_are_ignored(client):
    assert _post(client, _body(ip="203.0.113.7", agent="x")).status_code == 204
    assert set(_stored()[0]) == set(report_store._FIELDS)


def test_a_body_over_8000_bytes_is_refused(client):
    raw = json.dumps(_body(message="é" * 400, pad="p" * 8_000))
    response = client.post(
        "/api/report", content=raw.encode(), headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    assert _stored() == []


def _break(store, monkeypatch):
    if store.backend == "firestore":
        store.broken = True
    else:
        def fail():
            raise RuntimeError(MESSAGE)

        monkeypatch.setattr(report_store, "_connect", fail)


def test_a_failing_store_is_a_503_that_logs_no_message(client, store, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    _break(store, monkeypatch)
    response = _post(client, _body(message="hello"))
    assert response.status_code == 503
    assert response.json() == {"detail": {"message": "Could not send your report."}}
    assert "RuntimeError" in caplog.text
    assert MESSAGE not in caplog.text
    assert "hello" not in caplog.text


# ── The inbox ──


def _report(client, **changes):
    body = _body(**changes)
    assert _post(client, body).status_code == 204
    return body["report_id"]


def test_the_inbox_lists_reports_newest_first_with_what_they_point_at(client, key, monkeypatch):
    live = quest_store.store_quest(_quest())
    creator_store.create_creator("priya", "Priya")
    for moment, changes in [
        ("2026-12-01T10:00:00+00:00", {"target": live}),
        ("2026-12-02T10:00:00+00:00", {"target": "gone1234"}),
        ("2026-12-03T10:00:00+00:00", {"kind": "page", "target": "priya", "message": "Hmm"}),
        ("2026-12-04T10:00:00+00:00", {"kind": "page", "target": "nobody"}),
    ]:
        _at(monkeypatch, moment)
        _report(client, **changes)
    data = _inbox(client, key).json()
    reports = data["reports"]
    assert [(r["target"], r["target_exists"]) for r in reports] == [
        ("nobody", False),
        ("priya", True),
        ("gone1234", False),
        (live, True),
    ]
    assert set(reports[1]) == {
        "report_id", "kind", "target", "reason", "message",
        "created_at", "taken_down_at", "target_exists",
    }
    assert reports[1]["message"] == "Hmm"
    assert reports[1]["taken_down_at"] is None
    assert data["reports_more"] is False


def test_looking_never_counts_a_view(client, key):
    short_id = quest_store.store_quest(_quest())
    creator_store.create_creator("priya", "Priya")
    _report(client, target=short_id)
    _report(client, kind="page", target="priya")
    _inbox(client, key)
    assert quest_store.fetch_quest(short_id, count_view=False).views == 0
    assert creator_store.get_creator("priya").views == 0


def test_at_most_200_reports_and_a_flag_for_more(client, key, monkeypatch):
    for number in range(202):
        _at(monkeypatch, f"2026-12-01T10:{number // 60:02d}:{number % 60:02d}+00:00")
        _report(client, message=str(number))
    data = _inbox(client, key).json()
    assert len(data["reports"]) == 200
    assert data["reports_more"] is True
    assert data["reports"][0]["message"] == "201"


def test_the_existing_inbox_fields_are_unchanged(client, key):
    feedback_store.save_feedback(
        QuestFeedback(
            feedback_id=str(uuid.uuid4()),
            rating=4,
            message="Lovely",
            quest_id="11111111-1111-4111-8111-111111111111",
            occasion="date",
            budget="mid",
            place_ids=[],
        )
    )
    data = _inbox(client, key).json()
    assert set(data) == {
        "total", "average", "by_rating", "with_message", "visited",
        "more", "entries", "reports", "reports_more",
    }
    assert data["total"] == 1 and data["entries"][0]["message"] == "Lovely"
    assert data["reports"] == []


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer wrong", "Basic abc"])
def test_reports_in_the_inbox_need_the_key(client, key, header):
    report_id = _report(client)
    headers = {} if header is None else {"Authorization": header}
    calls = [
        client.get("/api/feedback/inbox", headers=headers),
        client.delete(f"/api/feedback/inbox/reports/{report_id}", headers=headers),
        client.post(f"/api/feedback/inbox/reports/{report_id}/take-down", headers=headers),
    ]
    for response in calls:
        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "bad_key"
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert len(_stored()) == 1


def test_with_no_key_configured_nobody_gets_in(client, monkeypatch):
    monkeypatch.setenv("FEEDBACK_INBOX_KEY_HASH", "")
    get_settings.cache_clear()
    report_id = _report(client)
    try:
        assert client.delete(
            f"/api/feedback/inbox/reports/{report_id}", headers=_auth("anything")
        ).status_code == 401
    finally:
        get_settings.cache_clear()


# ── Deleting ──


def test_deleting_a_report(client, key):
    report_id = _report(client)
    other = _report(client)
    path = f"/api/feedback/inbox/reports/{report_id}"
    assert client.delete(path, headers=_auth(key)).status_code == 204
    assert [r["report_id"] for r in _stored()] == [other]
    # Already gone is not an error.
    assert client.delete(path, headers=_auth(key)).status_code == 204


def test_a_bad_report_id_is_a_422(client, key):
    for call in (client.delete, client.post):
        suffix = "/take-down" if call == client.post else ""
        response = call(f"/api/feedback/inbox/reports/nope{suffix}", headers=_auth(key))
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "bad_id"


def test_deleting_a_report_leaves_what_it_pointed_at(client, key):
    short_id = quest_store.store_quest(_quest())
    report_id = _report(client, target=short_id)
    client.delete(f"/api/feedback/inbox/reports/{report_id}", headers=_auth(key))
    assert client.get(f"/api/quest/stored/{short_id}").status_code == 200


# ── Taking down ──


def _take_down(client, key, report_id):
    return client.post(f"/api/feedback/inbox/reports/{report_id}/take-down", headers=_auth(key))


def test_taking_down_a_quest(client, key, monkeypatch):
    short_id = quest_store.store_quest(_quest())
    other = quest_store.store_quest(_quest("Another"))
    report_id = _report(client, target=short_id)
    assert client.get(f"/api/quest/stored/{short_id}").status_code == 200
    _at(monkeypatch, "2026-12-05T09:00:00+00:00")
    response = _take_down(client, key, report_id)
    assert response.status_code == 200
    assert response.json() == {"taken_down": True}
    assert client.get(f"/api/quest/stored/{short_id}").status_code == 404
    assert client.get(f"/api/quest/stored/{other}").status_code == 200
    (kept,) = _inbox(client, key).json()["reports"]
    assert kept["report_id"] == report_id
    assert kept["taken_down_at"] == "2026-12-05T09:00:00+00:00"
    assert kept["target_exists"] is False


def test_a_taken_down_quest_leaves_a_creator_page_that_listed_it(client, key):
    short_id = quest_store.store_quest(_quest())
    token = creator_store.create_creator("priya", "Priya")
    client.post(
        "/api/creator/me/quests",
        headers=_auth(token),
        json={"short_id": short_id},
    )
    assert len(client.get("/api/creators/priya").json()["quests"]) == 1
    _take_down(client, key, _report(client, target=short_id))
    assert client.get("/api/creators/priya").json()["quests"] == []


def test_taking_down_a_page(client, key):
    creator_store.create_creator("priya", "Priya")
    report_id = _report(client, kind="page", target="Priya")
    assert client.get("/api/creators/priya").status_code == 200
    assert _take_down(client, key, report_id).json() == {"taken_down": True}
    assert client.get("/api/creators/priya").status_code == 404
    (kept,) = _stored()
    assert kept["taken_down_at"] is not None


def test_taking_down_what_is_already_gone_still_marks_the_report(client, key, monkeypatch):
    report_id = _report(client, target="gone1234")
    _at(monkeypatch, "2026-12-05T09:00:00+00:00")
    assert _take_down(client, key, report_id).json() == {"taken_down": False}
    assert _stored()[0]["taken_down_at"] == "2026-12-05T09:00:00+00:00"
    # A second time keeps the first time.
    _at(monkeypatch, "2026-12-06T09:00:00+00:00")
    assert _take_down(client, key, report_id).json() == {"taken_down": False}
    assert _stored()[0]["taken_down_at"] == "2026-12-05T09:00:00+00:00"


def test_taking_down_with_no_such_report(client, key):
    response = _take_down(client, key, str(uuid.uuid4()))
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "report_not_found"


def test_reposting_a_taken_down_report_keeps_the_take_down(client, key):
    short_id = quest_store.store_quest(_quest())
    body = _body(target=short_id)
    _post(client, body)
    _take_down(client, key, body["report_id"])
    _post(client, {**body, "message": "again"})
    assert _stored()[0]["taken_down_at"] is not None
    # Pointed somewhere else, it starts over.
    _post(client, {**body, "target": "other123"})
    assert _stored()[0]["taken_down_at"] is None


def test_a_failing_store_on_take_down_is_a_503(client, key, store, monkeypatch):
    report_id = _report(client)
    _break(store, monkeypatch)
    response = _take_down(client, key, report_id)
    assert response.status_code == 503
    assert MESSAGE not in response.text


# ── The rate limit ──


def _limited(monkeypatch):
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
    return rate_limit


def _feedback(client):
    return client.post(
        "/api/quest/feedback",
        json={
            "feedback_id": str(uuid.uuid4()),
            "rating": 4,
            "quest_id": "11111111-1111-4111-8111-111111111111",
            "occasion": "date",
            "budget": "mid",
        },
    )


def test_reports_have_their_own_allowance_of_ten_a_minute(client, monkeypatch):
    _limited(monkeypatch)
    statuses = [_post(client, _body()).status_code for _ in range(12)]
    assert statuses[:10] == [204] * 10
    assert statuses[10:] == [429, 429]
    assert len(_stored()) == 10


def test_reports_have_an_hourly_allowance_of_thirty(client, monkeypatch):
    rate_limit = _limited(monkeypatch)
    # Pretend each minute's allowance is fresh, so only the hour can refuse.
    minute = rate_limit._get_limiter("report", 10)
    statuses = []
    for _ in range(32):
        minute._hits.clear()
        statuses.append(_post(client, _body()).status_code)
    assert statuses[:30] == [204] * 30
    assert statuses[30:] == [429, 429]


def test_reports_and_feedback_do_not_spend_each_others_allowance(client, monkeypatch):
    _limited(monkeypatch)
    assert [_post(client, _body()).status_code for _ in range(11)][-1] == 429
    # Reports are cut off; feedback is untouched.
    assert [_feedback(client).status_code for _ in range(20)] == [204] * 20
    assert _feedback(client).status_code == 429
    # And feedback being cut off leaves a fresh caller of reports... the same
    # caller's reports are still on their own count (already spent above).
    assert _post(client, _body()).status_code == 429


def test_feedback_does_not_use_up_the_report_allowance(client, monkeypatch):
    _limited(monkeypatch)
    assert [_feedback(client).status_code for _ in range(21)][-1] == 429
    assert [_post(client, _body()).status_code for _ in range(10)] == [204] * 10
    assert _post(client, _body()).status_code == 429
