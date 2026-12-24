"""What a visitor reads when no plan can be made, and when the server crashes."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main
import rate_limit
from deps import get_nearby_places_service
from services.places_exceptions import LocationNotFoundError

_BACKEND = Path(__file__).resolve().parents[1]
ORIGIN = main.origins[0]
SECRET = "token=do-not-show-this"


class NobodyKnowsIt:
    """A places service for an area that cannot be found."""

    def __getattr__(self, name):
        async def not_found(*args, **kwargs):
            raise LocationNotFoundError("Location not found")

        return not_found


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(rate_limit_enabled=False),
    )
    monkeypatch.setattr(rate_limit, "_limiters", {})
    yield
    main.app.dependency_overrides.clear()


def _generate(location):
    main.app.dependency_overrides[get_nearby_places_service] = NobodyKnowsIt
    return TestClient(main.app, raise_server_exceptions=False).post(
        "/api/quest/generate",
        json={"location": location, "occasion": "date", "cost_estimate": "mid", "people": 2},
        headers={"Origin": ORIGIN},
    )


@pytest.mark.parametrize(
    "location, message",
    [
        (
            "Zzyzx Nowhere",
            "We couldn't find any places for a quest in Zzyzx Nowhere, "
            "so check the spelling or try a bigger area nearby.",
        ),
        (
            "17.4156,78.4347",
            "We couldn't find any places for a quest in your area, "
            "so try typing the name of a bigger area nearby.",
        ),
    ],
)
def test_no_places_is_said_in_a_visitors_words(location, message, caplog):
    with caplog.at_level(logging.WARNING, logger="quest_generator"):
        reply = _generate(location)

    assert reply.status_code == 422
    assert reply.json() == {"detail": {"message": message}}
    assert "API key" not in reply.text
    # The team still gets the hint.
    assert any(
        "quest_no_places" in r.getMessage() and "API key" in r.getMessage()
        for r in caplog.records
    )


@pytest.fixture
def crashing_route(monkeypatch):
    async def crash(*args, **kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr("routes.assemble_quest", crash)


def test_a_crash_reply_can_be_read_by_the_site(crashing_route, caplog):
    reply = _generate("Banjara Hills")

    assert reply.status_code == 500
    assert reply.headers["access-control-allow-origin"] == ORIGIN
    assert reply.json() == {
        "detail": {"message": "Something went wrong on our side, so please try again in a moment."}
    }
    assert SECRET not in reply.text

    (record,) = [r for r in caplog.records if r.name == "main"]
    assert record.levelno == logging.ERROR
    assert record.getMessage() == "unhandled_error method=POST path=/api/quest/generate"
    assert str(record.exc_info[1]) == SECRET  # the traceback goes to the log


# Its own process: reporting is switched on when the app is imported.
_CRASH_WITH_SENTRY = """
import json, sentry_sdk
from sentry_sdk.transport import Transport

sent = []

class Keep(Transport):
    def capture_envelope(self, envelope):
        event = envelope.get_event()
        if event:
            sent.append([v["value"] for v in event["exception"]["values"]])

real_init = sentry_sdk.init
sentry_sdk.init = lambda **options: real_init(transport=Keep(), **options)

from fastapi.testclient import TestClient
import main, routes

async def crash(*args, **kwargs):
    raise RuntimeError("boom")

routes.assemble_quest = crash
status = TestClient(main.app).post(
    "/api/quest/generate", json={"location": "x", "occasion": "date", "cost_estimate": "mid", "people": 2}
).status_code
sentry_sdk.flush()
print(json.dumps([status, sent]))
"""


def test_a_crash_still_reaches_sentry_once():
    pytest.importorskip("sentry_sdk")
    done = subprocess.run(
        [sys.executable, "-c", _CRASH_WITH_SENTRY],
        cwd=_BACKEND,
        env={
            **os.environ,
            "SENTRY_DSN": "https://public@example.invalid/1",
            "PLACES_RATE_LIMIT_ENABLED": "false",
            "GOOGLE_PLACES_API_KEY": "made-up-not-a-key",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    status, sent = json.loads(done.stdout.strip().splitlines()[-1])
    assert status == 500
    assert len(sent) == 1 and "boom" in sent[0]
