"""The forecast lookup when the weather service fails, against a fake
transport. No network."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta

import httpx
import pytest

from models import DayPart, Occasion
from services import weather_service
from tests.test_quest_plan import PoolProvider, _city, _request

LAT, LNG = 17.4401, 78.3489
FORECAST = {
    "utc_offset_seconds": 19800,
    "hourly": {
        "time": ["2026-12-03T17:00", "2026-12-03T18:00"],
        "precipitation_probability": [10, 80],
        "apparent_temperature": [27.0, 26.0],
    },
}
# What the service could say back, with what was sent in it.
QUOTES_THE_POSITION = (
    f"Value out of range: latitude={LAT}&longitude={LNG} "
    f"(https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LNG})"
)


class Service:
    """A fake weather service: answers in turn, the last one over and over,
    on a clock that only moves when told to."""

    def __init__(self, monkeypatch) -> None:
        self.now = 1000.0
        self.answers: list = [self.ok()]
        # How long each try takes, in turn.
        self.takes: list[float] = []
        self.requests: list[httpx.Request] = []
        self.clients = 0
        self.timeouts: list[float] = []
        self.pauses: list[float] = []
        real_client = httpx.AsyncClient

        def client(**kwargs):
            self.clients += 1
            self.timeouts.append(kwargs["timeout"].read)
            return real_client(transport=httpx.MockTransport(self.handle), **kwargs)

        async def sleep(seconds: float) -> None:
            self.pauses.append(seconds)
            self.now += seconds

        monkeypatch.setattr(weather_service.httpx, "AsyncClient", client)
        monkeypatch.setattr(weather_service.asyncio, "sleep", sleep)
        monkeypatch.setattr(weather_service.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(weather_service, "_cache", {})

    @staticmethod
    def ok() -> httpx.Response:
        return httpx.Response(200, json=FORECAST)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.takes:
            self.now += self.takes.pop(0)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(
            answer.status_code, content=answer.content, headers=answer.headers
        )


@pytest.fixture
def service(monkeypatch) -> Service:
    return Service(monkeypatch)


@pytest.fixture(autouse=True)
def logs(caplog):
    caplog.set_level(logging.INFO, logger=weather_service.__name__)
    return caplog


def _lines(logs, start: str = "weather_check_") -> list[str]:
    return [
        m
        for r in logs.records
        if r.name == weather_service.__name__
        and (m := r.getMessage()).startswith(start)
    ]


async def _ask() -> dict | None:
    return await weather_service._forecast(LAT, LNG)


async def test_a_good_answer_takes_one_try(service, logs):
    assert await _ask() == FORECAST
    assert len(service.requests) == 1 and service.timeouts == [4.0]
    assert _lines(logs) == []


# ── Saying why ───────────────────────────────────────────────────────────────


async def test_a_refusal_is_logged_with_its_status_and_reason(service, logs):
    service.answers = [
        httpx.Response(
            429,
            json={"error": True, "reason": "Daily API request limit of 10000\n  exceeded."},
        )
    ]
    assert await _ask() is None

    assert _lines(logs) == [
        "weather_check_failed err_type=HTTPStatusError status=429 "
        "reason='Daily API request limit of # exceeded.' attempt=1",
        "weather_check_failed err_type=HTTPStatusError status=429 "
        "reason='Daily API request limit of # exceeded.' attempt=2",
    ]


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(400, json={"error": True, "reason": QUOTES_THE_POSITION}),
        httpx.Response(400, text=f"<html>{QUOTES_THE_POSITION}</html>"),
        httpx.Response(400, json={"detail": QUOTES_THE_POSITION}),
        httpx.Response(200, text=QUOTES_THE_POSITION),
        # Long enough that the cut falls among the digits.
        httpx.Response(400, text="x" * 110 + f" {LAT} {LNG}"),
        httpx.ConnectError(QUOTES_THE_POSITION),
        httpx.ReadTimeout(QUOTES_THE_POSITION),
        RuntimeError(QUOTES_THE_POSITION),
    ],
)
async def test_the_position_never_reaches_the_log(service, logs, reply):
    service.answers = [reply]
    assert await _ask() is None

    lines = _lines(logs)
    assert lines
    for line in lines:
        reason = line.split("reason=", 1)[1].rsplit(" attempt=", 1)[0]
        assert not any(c.isdigit() for c in reason), line
        assert "open-meteo" not in line
    for secret in ["17.4401", "78.3489", "17.4", "78.3", "4401", "3489"]:
        assert secret not in logs.text


@pytest.mark.parametrize(
    "reply, said",
    [
        (httpx.Response(502, text="<h1>Bad\n\tgateway</h1>"), "<h#>Bad gateway</h#>"),
        (httpx.Response(403, text='{"reason":7}'), '{"reason":#}'),
        (httpx.Response(403, text='["no"]'), '["no"]'),
        (httpx.Response(403), ""),
    ],
)
async def test_without_a_reason_the_start_of_the_reply_is_logged(service, logs, reply, said):
    service.answers = [reply]
    await _ask()
    assert f"reason={said!r} attempt=1" in _lines(logs)[0]


async def test_a_long_reason_is_cut(service, logs):
    service.answers = [httpx.Response(400, json={"reason": "word " * 100})]
    await _ask()
    reason = _lines(logs)[0].split("reason='")[1].split("' attempt=")[0]
    assert len(reason) == 120


async def test_no_reply_is_status_none(service, logs):
    service.answers = [httpx.ConnectError("refused")]
    await _ask()
    assert _lines(logs)[0] == (
        "weather_check_failed err_type=ConnectError status=none reason='' attempt=1"
    )


# ── How long an answer is kept ───────────────────────────────────────────────


async def test_a_failure_is_asked_again_after_two_minutes_and_not_before(service):
    service.answers = [httpx.Response(400)]
    assert await _ask() is None
    service.answers = [service.ok()]

    service.now += 119
    assert await _ask() is None
    assert len(service.requests) == 1

    service.now += 2
    assert await _ask() == FORECAST
    assert len(service.requests) == 2


async def test_a_success_is_kept_for_thirty_minutes(service):
    await _ask()
    service.now += 1799
    assert await _ask() == FORECAST
    assert len(service.requests) == 1

    service.now += 2
    await _ask()
    assert len(service.requests) == 2


# ── The second try ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "failure, first_status",
    [
        (httpx.Response(503), "503"),
        (httpx.Response(500), "500"),
        (httpx.Response(429), "429"),
        (httpx.ConnectError("refused"), "none"),
        (httpx.ReadError("reset"), "none"),
        (httpx.RemoteProtocolError("disconnected"), "none"),
    ],
)
async def test_a_quick_passing_failure_is_tried_once_more(service, logs, failure, first_status):
    service.answers = [failure, service.ok()]
    service.takes = [1.4]

    assert await _ask() == FORECAST

    assert len(service.requests) == 2
    # A new connection, after the pause, with the shorter limit.
    assert service.clients == 2
    assert service.pauses == [0.3]
    assert service.timeouts == [4.0, 2.5]
    assert _lines(logs)[-1] == f"weather_check_retry_ok first_status={first_status}"
    assert [r.levelno for r in logs.records if "retry_ok" in r.getMessage()] == [logging.INFO]


@pytest.mark.parametrize(
    "failure, takes",
    [
        (httpx.Response(400), 0.1),
        (httpx.Response(401), 0.1),
        (httpx.Response(404), 0.1),
        (httpx.Response(302, headers={"location": "https://elsewhere.test"}), 0.1),
        (httpx.Response(200, text="not json"), 0.1),
        (httpx.ReadTimeout("slow"), 0.1),
        (httpx.ConnectTimeout("slow"), 0.1),
        (httpx.Response(503), 1.6),
        (httpx.ConnectError("refused late"), 1.6),
    ],
)
async def test_other_failures_are_not_tried_again(service, logs, failure, takes):
    service.answers = [failure, service.ok()]
    service.takes = [takes]

    assert await _ask() is None

    assert len(service.requests) == 1 and service.pauses == []
    [line] = _lines(logs)
    assert line.endswith("attempt=1")


async def test_two_failures_give_nothing(service, logs):
    service.answers = [httpx.Response(503), httpx.ReadTimeout("slow"), service.ok()]

    assert await _ask() is None

    assert len(service.requests) == 2
    assert [line.rsplit(" ", 1)[1] for line in _lines(logs)] == ["attempt=1", "attempt=2"]


async def test_a_reply_that_never_comes_is_cut_off_whole(monkeypatch, logs):
    """The limit holds even when no single read times out."""

    async def never(request):
        await asyncio.Event().wait()

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        weather_service.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(never), **kw),
    )
    monkeypatch.setattr(weather_service, "_cache", {})
    monkeypatch.setattr(weather_service, "_REQUEST_TIMEOUT_S", 0.05)

    assert await asyncio.wait_for(_ask(), 2) is None
    assert "err_type=TimeoutError status=none" in _lines(logs)[0]


def test_the_most_a_failing_service_adds_to_a_wait():
    worst = (
        weather_service._RETRY_WITHIN_S
        + weather_service._RETRY_PAUSE_S
        + weather_service._RETRY_TIMEOUT_S
    )
    assert worst == pytest.approx(4.3)
    assert weather_service._REQUEST_TIMEOUT_S <= worst


# ── Rain a long way ahead ────────────────────────────────────────────────────


def _two_wet_weeks() -> httpx.Response:
    """14 days from 23 December, every evening pouring."""
    days = [date(2026, 12, 23) + timedelta(days=n) for n in range(14)]
    return httpx.Response(200, json={
        "utc_offset_seconds": 19800,
        "hourly": {
            "time": [f"{day}T20:00" for day in days],
            "precipitation_probability": [95] * 14,
            "apparent_temperature": [21.0] * 14,
        },
    })


async def test_two_weeks_are_asked_for_in_one_call(service):
    await _ask()
    assert service.requests[0].url.params["forecast_days"] == "14"


@pytest.mark.parametrize(
    ("days_ahead", "rain"), [(0, True), (7, True), (8, None), (10, None), (13, None)]
)
async def test_rain_is_believed_a_week_ahead_and_no_further(service, days_ahead, rain):
    service.answers = [_two_wet_weeks()]
    day = date(2026, 12, 23) + timedelta(days=days_ahead)

    assert await weather_service.rain_expected(LAT, LNG, 20, day) is rain
    # How warm it will feel is known for every day on offer.
    assert await weather_service.feels_like_by_hour(LAT, LNG, day) == {20: 21.0}
    assert len(service.requests) == 1


async def test_rain_with_no_day_named_is_todays(service):
    service.answers = [_two_wet_weeks()]
    assert await weather_service.rain_expected(LAT, LNG, 20) is True


# ── Fail-open ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "answer",
    [httpx.Response(503), httpx.Response(200, json=["not", "a", "forecast"]), RuntimeError("x")],
)
async def test_every_reader_gets_unknown(service, answer):
    service.answers = [answer]

    assert await weather_service.rain_expected(LAT, LNG, 17, date(2026, 12, 3)) is None
    assert await weather_service.utc_offset_minutes(LAT, LNG) is None
    assert await weather_service.feels_like_by_hour(LAT, LNG) is None


async def test_a_fault_in_reading_the_reason_does_not_escape(service, logs, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    service.answers = [httpx.Response(400, text="no")]
    monkeypatch.setattr(weather_service.re, "sub", boom)

    assert await _ask() is None
    assert "status=400 reason='' attempt=1" in _lines(logs)[0]


def test_a_quest_still_builds_when_the_weather_service_fails(service, monkeypatch):
    # conftest keeps the weather out of quests; here the real lookups run.
    for name, real in [
        ("rain_expected", weather_service.rain_expected),
        ("place_utc_offset", weather_service.utc_offset_minutes),
        ("place_feels_like", weather_service.feels_like_by_hour),
    ]:
        monkeypatch.setattr(f"quest_generator.{name}", real)
    service.answers = [httpx.Response(503)]
    from tests.test_quest_plan import _quest

    quest = _quest(PoolProvider(_city()), _request(Occasion.solo, DayPart.morning, 3))

    assert len(quest.stops) == 3
    assert quest.weather_note is None
    # One lookup in two tries serves all three questions a quest asks.
    assert len(service.requests) == 2
