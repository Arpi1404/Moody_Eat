"""Quest intros and place-card blurbs from a text model, or fallback text.

Any provider with a chat-completions endpoint works. Three settings choose it
(see config.py): TEXT_MODEL_URL, TEXT_MODEL_NAME and TEXT_MODEL_API_KEY. With
any of them missing, nothing is sent and the fallback text is used. Whenever a
configured model's answer is not used, one log line says why. The key, the
prompt and the full response are never logged.

`python -m scripts.check_text_model` tries the settings out.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import time
from typing import Any

import httpx

from config import get_settings
from models import NARRATIVE_MAX, PlaceBlurbIn
from quest_templates import OPEN_AIR_PRIMARY_TYPES

logger = logging.getLogger(__name__)


# The intro is awaited while a quest is being built, so this is the most a slow
# provider can add to anyone's wait. It is a limit on the whole exchange.
NARRATIVE_TIMEOUT_SECONDS = 8.0
# Blurbs are fetched after the places are already on screen, and are longer.
BLURBS_TIMEOUT_SECONDS = 20.0
# The intro's token ceiling. Its three sentences need far less than this: the
# room is for a model that thinks before it answers, because providers can
# count the thinking against the same ceiling, and not every model lets it be
# turned off. With too little room the answer comes back empty or cut off.
NARRATIVE_MAX_TOKENS = 800

# How much of a provider's error message goes into a log line.
_ERROR_SNIPPET_MAX = 200
# A stretch of an error message this long that also appears in the prompt means
# the provider is quoting the request back.
_ECHO_WINDOW = 24
# A stretch of the key this long is hidden, for messages that quote part of it.
_KEY_PIECE = 8

# Tags that say nothing about what a place is.
_VAGUE_TYPES = frozenset(
    {"establishment", "point_of_interest", "premise", "food", "store"}
)

# Praise that no fact can back up. The intro's prompt forbids these words; an
# answer is not checked for them. When measured (28 Nov 2026), no intro written to rules
# that forbid them used one, so a check would have refused nothing.
ADVERT_WORDS = (
    "perfect", "hidden gem", "cozy", "vibrant", "indulge", "unwind", "nestled",
    "delight", "artisanal", "decadent", "twinkling", "lush", "charming",
)


def _fallback_blurb(place: PlaceBlurbIn, mood: str, budget: str) -> str:
    """Deterministic, human-ish line when API is unavailable."""
    h = int(hashlib.md5(place.provider_id.encode(), usedforsecurity=False).hexdigest()[:8], 16)
    types_hint = ""
    if place.types:
        t = next(
            (x for x in place.types if x not in ("establishment", "point_of_interest", "premise")),
            None,
        )
        if t:
            types_hint = t.replace("_", " ")
    vibe = [
        "A solid pick for",
        "Worth a stop when you're after",
        "Fits the bill for",
        "Great when you want",
    ][h % 4]
    tail = f"a {mood} outing" if not types_hint else f"a {mood} {types_hint} vibe"
    return f"{vibe} {tail} — and it fits your {budget} plan."


@dataclass(frozen=True)
class TextModel:
    url: str
    name: str
    api_key: str


def configured_text_model() -> TextModel | None:
    """The model to ask, or None unless all three settings have a value."""
    settings = get_settings()
    values = (
        settings.text_model_url.strip(),
        settings.text_model_name.strip(),
        settings.text_model_api_key.strip(),
    )
    return TextModel(*values) if all(values) else None


def _headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "content-type": "application/json",
    }


def _extract_text(data: dict[str, Any]) -> str:
    try:
        return (data["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def _finish_reason(data: Any) -> str | None:
    try:
        reason = data["choices"][0]["finish_reason"]
    except (KeyError, IndexError, TypeError):
        return None
    return reason if isinstance(reason, str) else None


# Some reasoning models put their working in the answer, ahead of the reply.
_THINKING_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def _without_thinking(text: str) -> str:
    text = _THINKING_RE.sub("", text).strip()
    # Unfinished working: there is no reply in it.
    return "" if "<think>" in text else text


def _error_message(res: httpx.Response) -> str:
    """The provider's own words, from the usual places or else the raw body."""
    try:
        body = res.json()
        error = body.get("error", body) if isinstance(body, dict) else None
        if isinstance(error, str):
            return error
        if isinstance(error, dict):
            for field in ("message", "detail"):
                if isinstance(error.get(field), str):
                    return error[field]
    except ValueError:
        pass
    return res.text


def _safe_snippet(message: str, api_key: str, prompt: str) -> str:
    """A short piece of an error message that is safe to log."""
    text = " ".join(message.split()).replace(api_key, "[key]")
    for start in range(len(api_key) - _KEY_PIECE + 1):
        text = text.replace(api_key[start : start + _KEY_PIECE], "[key]")
    text = text[:_ERROR_SNIPPET_MAX]
    # Compared without spacing or escapes, so a JSON-quoted echo still matches.
    def bare(value: str) -> str:
        return re.sub(r"\\[nrt]|[\s\\]", "", value)

    quoted, sent = bare(text), bare(prompt)
    if any(
        quoted[i : i + _ECHO_WINDOW] in sent
        for i in range(len(quoted) - _ECHO_WINDOW + 1)
    ):
        return "[withheld: it repeats the request]"
    return text


@dataclass(frozen=True)
class ModelReply:
    text: str = ""
    # None when `text` can be used; otherwise a short word for what went wrong.
    problem: str | None = None
    status: int | None = None
    detail: str = ""


async def ask_model(
    model: TextModel, prompt: str, max_tokens: int, timeout: float
) -> ModelReply:
    """Send one prompt. Never raises: a failure comes back as a ModelReply."""
    body = {
        "model": model.name,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            # httpx times each read separately, so a reply that trickles in
            # needs a limit on the whole exchange too.
            res = await asyncio.wait_for(
                client.post(model.url, headers=_headers(model.api_key), json=body),
                timeout,
            )
        if not res.is_success:
            return ModelReply(
                problem="http_status",
                status=res.status_code,
                detail=_safe_snippet(_error_message(res), model.api_key, prompt),
            )
        try:
            data = res.json()
        except ValueError:
            return ModelReply(problem="not_json", status=res.status_code)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        return ModelReply(problem="timeout", detail=f"no answer in {timeout:g}s")
    except Exception as exc:  # noqa: BLE001 - a quest must not fail over this
        # Only the type: some of these messages quote the address or a header.
        return ModelReply(problem="request_failed", detail=type(exc).__name__)

    text = _without_thinking(_extract_text(data))
    finish = _finish_reason(data)
    if not text:
        problem = "empty_answer"
    elif finish == "length":
        # The token ceiling cut it off, most likely in mid-sentence.
        problem = "cut_off"
    else:
        return ModelReply(text=text, status=res.status_code)
    detail = f"finish_reason={_safe_snippet(finish or 'none', model.api_key, prompt)}"
    return ModelReply(problem=problem, status=res.status_code, detail=detail)


def _log_fallback(what: str, reply: ModelReply) -> None:
    logger.warning(
        "%s_fallback reason=%s status=%s detail=%r",
        what,
        reply.problem,
        reply.status if reply.status is not None else "none",
        reply.detail,
    )


# Anything that gives a position as numbers: degrees, a decimal with three or
# more places, a Plus Code, or a bare pair of numbers.
_POSITION_RES = (
    re.compile(r"°"),
    re.compile(r"\d\.\d{3,}"),
    re.compile(r"\b[23456789CFGHJMPQRVWX]{4,8}\+[23456789CFGHJMPQRVWX]{2,3}\b", re.I),
    re.compile(
        r"^\W*[-+]?\d+(?:\.\d+)?\s*[NSEW]?\s*[,;/ ]\s*[-+]?\d+(?:\.\d+)?\s*[NSEW]?\W*$",
        re.I,
    ),
)


def _prompt_area(location: str) -> str:
    """The area as it may go into a prompt, or "" to leave it out.

    The caller passes a readable label already. This is the last check that a
    device position, however it is written, never reaches the provider.
    """
    area = " ".join(location.split())
    # "your area" is what the caller passes when it only has coordinates.
    if area.lower() == "your area" or any(p.search(area) for p in _POSITION_RES):
        return ""
    return area[:120]


async def generate_place_blurbs(
    places: list[PlaceBlurbIn],
    mood: str,
    budget: str,
    people: int,
) -> dict[str, str]:
    if not places:
        return {}

    model = configured_text_model()
    if model is None:
        return {p.provider_id: _fallback_blurb(p, mood, budget) for p in places}

    # The endpoint is public and takes free text, so what goes into the prompt
    # is cut to the sizes real values have.
    payload_places: list[dict[str, Any]] = [
        {
            "id": p.provider_id[:300],
            "name": p.name[:120],
            "types": [t[:40] for t in p.types[:8]] if p.types else [],
        }
        for p in places
    ]

    prompt = f"""You write ultra-short venue taglines for a travel app (not marketing fluff).

Trip: mood={mood[:40]!r}, budget tier={budget[:40]!r}, party size={people}.

For each place below, return ONE JSON object only, no markdown:
{{"blurbs":[{{"id":"<exact id>","text":"<one line max 120 chars>"}}]}}

Rules:
- One line each; vivid, specific; mention vibe or social context when natural.
- Do not repeat the place name verbatim if avoidable.
- Match the user's mood and budget subtly.
- JSON only.

Places:
{json.dumps(payload_places, ensure_ascii=False)}
"""

    reply = await ask_model(model, prompt, 2048, BLURBS_TIMEOUT_SECONDS)
    if reply.problem:
        _log_fallback("blurbs", reply)
        return {p.provider_id: _fallback_blurb(p, mood, budget) for p in places}

    try:
        text = re.sub(r"^```(?:json)?\s*", "", reply.text)
        text = re.sub(r"\s*```\s*$", "", text)
        parsed = json.loads(text)
        out: dict[str, str] = {}
        for row in parsed.get("blurbs", []):
            pid = row.get("id")
            line = (row.get("text") or "").strip()
            if pid and line:
                out[str(pid)] = line[:200]
        for p in places:
            if p.provider_id not in out:
                logger.info("blurbs_fallback reason=missing_blurb")
                out[p.provider_id] = _fallback_blurb(p, mood, budget)
        return out
    except (json.JSONDecodeError, TypeError, KeyError, AttributeError) as e:
        logger.warning("blurbs_fallback reason=parse err_type=%s", type(e).__name__)
        return {p.provider_id: _fallback_blurb(p, mood, budget) for p in places}


# What the outing is called in a sentence, by occasion and time of day. The
# None entry is for callers that do not say when it starts.
# Mirrored by rebuildNarrative in frontend/src/pages/QuestPage.tsx, which
# rewrites the sentence after a stop is swapped: change one, change both.
_OUTING_PHRASES: dict[str, dict[str | None, str]] = {
    "date": {
        "morning": "morning date",
        "afternoon": "afternoon date",
        "evening": "evening date",
        "night": "date night",
        None: "date",
    },
    "friends": {
        "morning": "morning out with friends",
        "afternoon": "afternoon out with friends",
        "evening": "evening out with friends",
        "night": "night out with friends",
        None: "outing with friends",
    },
    "solo": {
        "morning": "solo morning",
        "afternoon": "solo afternoon",
        "evening": "solo evening",
        "night": "solo night out",
        None: "solo outing",
    },
    "family": {
        "morning": "family morning out",
        "afternoon": "family afternoon out",
        "evening": "family evening out",
        "night": "family night out",
        None: "family outing",
    },
}
# "mid" is our word for the middle budget, not one a person would use, so it
# adds nothing to the sentence.
_BUDGET_WORDS: dict[str, str] = {"cheap": "budget-friendly", "splurge": "splurge-worthy"}


def _outing_phrase(occasion: str, cost_estimate: str, day_part: str | None) -> str:
    """The outing in words: "An evening date", "A budget-friendly solo morning"."""
    by_part = _OUTING_PHRASES.get(occasion)
    if by_part is None:
        phrase = f"{occasion} outing"
    else:
        phrase = by_part.get(day_part) or by_part[None]
    budget = _BUDGET_WORDS.get(cost_estimate)
    if budget:
        phrase = f"{budget} {phrase}"
    article = "An" if phrase[:1].lower() in "aeiou" else "A"
    return f"{article} {phrase}"


def _fallback_narrative(
    location: str,
    occasion: str,
    cost_estimate: str,
    stop_names: list[str],
    day_part: str | None = None,
) -> str:
    lead = _outing_phrase(occasion, cost_estimate, day_part)
    intro = f"{lead} in {location}" if location else lead
    if not stop_names:
        return f"{intro}."
    if len(stop_names) == 1:
        return f"{intro}, built around {stop_names[0]}."
    first, last = stop_names[0], stop_names[-1]
    between = stop_names[1:-1]
    if not between:
        return f"{intro}: start at {first}, then finish at {last}."
    if len(between) == 1:
        middle = between[0]
    else:
        middle = f"{', '.join(between[:-1])} and {between[-1]}"
    return f"{intro}: start at {first}, move on to {middle}, then finish at {last}."


# ── The facts and the prompt for a model-written intro ───────────────────────
#
# The model is given little that it could get wrong: no ratings, prices or
# lengths, no time but the start, and how two places connect only as words.
# With three or more places nothing is said about the way between them: given
# one fact about all the legs, answers also had you ride to the first place.
# (With an end time to place, one answer in 32 gave it to the last stop's
# start.)

_TYPE_RE = re.compile(r"[a-z]+(?:_[a-z]+)*")
# Words in Google's type names that take a capital. Left lowercase, the model
# copies them as "italian restaurant".
_PROPER_ADJECTIVES = frozenset(
    "afghani african american asian brazilian chinese european french greek "
    "indian indonesian italian japanese korean lebanese mediterranean mexican "
    "spanish thai turkish vietnamese".split()
) | {"north", "south"}

# What a stop is for, by the kind of stop the engine planned (TemplateStop.role
# in quest_templates.py). "meal" is named by the hour and "walk" and "activity"
# also go by what the place mainly is: see _purpose.
_ROLE_PURPOSES = {
    "coffee": "coffee",
    "dessert": "dessert",
    "drinks": "drinks",
    "sight": "a look around",
    "quiet": "some quiet time",
}
_ACTIVITY_PURPOSES = {
    "bowling_alley": "bowling",
    "movie_theater": "a film",
    "video_arcade": "games",
    "amusement_center": "games",
    "karaoke": "karaoke",
    "comedy_club": "comedy",
    "ice_skating_rink": "ice skating",
    "go_karting_venue": "go-karting",
    "miniature_golf_course": "mini golf",
}
# Places somebody goes to look at things. A walk stop can fall back to one.
_SIGHT_TYPES = frozenset({
    "tourist_attraction", "museum", "art_museum", "history_museum",
    "art_gallery", "cultural_center", "cultural_landmark", "historical_place",
    "historical_landmark", "monument", "sculpture", "castle", "planetarium",
    "aquarium", "zoo", "hindu_temple", "buddhist_temple", "church", "mosque",
    "synagogue", "shinto_shrine",
})
# A mall can fill a treat or an activity, and says nothing about either.
_ANYTHING_TYPES = frozenset({"shopping_mall"})
# Types that say no more than the purpose already does.
_SAID_BY_PURPOSE = {
    "breakfast": {"restaurant"},
    "lunch": {"restaurant"},
    "dinner": {"restaurant"},
    "coffee": {"cafe", "coffee_shop"},
    "dessert": {"dessert_shop", "dessert_restaurant"},
    "drinks": {"bar"},
    "bowling": {"bowling_alley"},
    "a film": {"movie_theater"},
    "karaoke": {"karaoke"},
    "comedy": {"comedy_club"},
    "ice skating": {"ice_skating_rink"},
    "go-karting": {"go_karting_venue"},
    "mini golf": {"miniature_golf_course"},
}
# A walk of this many minutes or fewer is "short", and so is a ride.
_SHORT_WALK_MINUTES = 10
_SHORT_RIDE_MINUTES = 15


def _meal_at(start: time | None) -> str:
    if start is None:
        return "a meal"
    if 4 <= start.hour < 11:
        return "breakfast"
    if 11 <= start.hour < 17:
        return "lunch"
    # The small hours count with the evening before.
    return "dinner"


def _purpose(role: str | None, primary_type: str | None, start: time | None) -> str:
    """What a stop is for, in plain words, or "" when nothing says."""
    primary = (primary_type or "").casefold()
    if primary in _ANYTHING_TYPES and role in ("dessert", "activity", "walk"):
        return "something to do"
    if role == "meal":
        return _meal_at(start)
    if role == "walk":
        return "a look around" if primary in _SIGHT_TYPES else "a walk"
    if role == "activity":
        if primary in _ACTIVITY_PURPOSES:
            return _ACTIVITY_PURPOSES[primary]
        if primary in OPEN_AIR_PRIMARY_TYPES:
            return "time outdoors"
        return "a look around" if primary in _SIGHT_TYPES else "something to do"
    return _ROLE_PURPOSES.get(role or "", "")


def _plain_kind(primary_type: str | None, purpose: str) -> str:
    """What kind of place it is, when that adds to what the stop is for."""
    kind = (primary_type or "").strip().casefold()
    if (
        kind in _VAGUE_TYPES
        or kind == "tourist_attraction"
        or kind in _SAID_BY_PURPOSE.get(purpose, ())
        or len(kind) > 60
        or not _TYPE_RE.fullmatch(kind)
    ):
        return ""
    return " ".join(
        word.capitalize() if word in _PROPER_ADJECTIVES else word
        for word in kind.split("_")
    )


def _connection(minutes: int | None, mode: str | None) -> str:
    """How one stop leads to the next, with no number in it."""
    if minutes is None or not mode:
        return ""
    if mode == "walking":
        return "a short walk" if minutes <= _SHORT_WALK_MINUTES else "a walk"
    return "a short ride" if minutes <= _SHORT_RIDE_MINUTES else "a ride"


def _clock(at: time) -> str:
    return f"{at.hour % 12 or 12}:{at.minute:02d} {'am' if at.hour < 12 else 'pm'}"


def _group(people: int) -> str:
    # A head count ("People: 5") came back as "your five friends", six people.
    others = people - 1
    if not others:
        return "just you"
    return f"you and {others} other {'person' if others == 1 else 'people'}"


def _only_connection(stops: Sequence[Mapping[str, Any]]) -> tuple[str, bool] | None:
    """("walk" or "ride", short) for the way between the two places of a
    two-stop quest, or None: any other number of stops, or an unknown way."""
    if len(stops) != 2:
        return None
    way = _connection(stops[0].get("travel_to_next_minutes"), stops[0].get("travel_mode"))
    return (way.split()[-1], "short" in way) if way else None


def _connection_fact(stops: Sequence[Mapping[str, Any]]) -> str:
    connection = _only_connection(stops)
    if connection is None:
        return ""
    kind, short = connection
    return f"From the first place to the second: a {'short ' if short else ''}{kind}"


def _stop_facts(number: int, stop: Mapping[str, Any]) -> str:
    # "Place", not "Stop": the answer must not say stop, and labels get copied.
    lines = [f"Place {number}", f"Name: {' '.join(stop['name'].split())}"]
    purpose = _purpose(stop.get("role"), stop.get("primary_type"), stop.get("start"))
    if purpose:
        lines.append(f"What it is for: {purpose}")
    kind = _plain_kind(stop.get("primary_type"), purpose)
    if kind:
        lines.append(f"Kind of place: {kind}")
    return "\n".join(lines)


def _intro_prompt(
    location: str,
    occasion: str,
    people: int,
    stops: Sequence[Mapping[str, Any]],
    day_part: str | None,
    day_name: str | None = None,
) -> str:
    facts = [f"Occasion: {occasion}", f"Who is going: {_group(people)}"]
    if day_part:
        facts.append(f"Time of day: {day_part}")
    if day_name:
        facts.append(f"The day: {day_name}, which you may name once")
    area = _prompt_area(location)
    if area:
        facts.append(f"Area: {area}")
    start = stops[0].get("start") if stops else None
    if start is not None:
        facts.append(f"Starts at: {_clock(start)}")
    if connection := _connection_fact(stops):
        facts.append(connection)
    blocks = ["\n".join(facts)]
    blocks += [_stop_facts(i, stop) for i, stop in enumerate(stops, 1)]
    facts_text = "\n\n".join(blocks)
    # No example sentences: whatever is quoted here comes back in the answers.
    return f"""You write the opening lines shown above a list of places in an app. Use only the facts given.

Rules:
- One to three sentences, at most 45 words. When everything is said, end; never add a sentence to fill space.
- Say what happens, in order, naming each place exactly as given, once, where you reach it, with what it is there for. Copy each name character for character, symbols included.
- Then, only if the facts support it, add one thing that helps: how the places connect, or when it starts. With one place, or nothing useful to add, end there. If you are running long, leave out the connection and the kinds of place. With three or more places, always leave out the kinds of place.
- The only number allowed is the start time, written as given. Who is going tells you whom you are writing for: never count them, in digits or in words.
- Say how the places connect only if the facts do, once, in the words given, and never as minutes. Say nothing else about distance or travel (nearby, close, around the corner and the like).
- Nothing about a place beyond the facts: no decor, lighting, views, atmosphere, food, drink, crowds, service, history, ratings or price. No praise or advert words such as {", ".join(ADVERT_WORDS)}.
- Speak to the reader as "you". No exclamation marks, questions, lists or quotation marks.
- Never write any of these words: outing, plan, stop, budget.

Facts:

{facts_text}
"""


_CLOCK_RE = re.compile(
    r"\b(?:(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<half>[ap])\.?\s?m\b\.?"
    r"|(?P<h24>\d{1,2}):(?P<m24>\d{2})"
    r"|(?P<word>noon|midday|midnight))",
    re.IGNORECASE,
)
_NUMBER_WORDS = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    "fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|"
    "fifty|sixty|ninety"
)
_LENGTH_IN_WORDS_RE = re.compile(
    rf"\b(?:{_NUMBER_WORDS}|hundred|half(?:\s+an?)?|an)"
    r"[\s\u00a0\u2010-\u2015-]+(?:min(?:ute)?s?|hours?|hrs?)\b",
    re.IGNORECASE,
)
# "seven o'clock", and a bare "at seven": times this check cannot compare.
_LOOSE_TIME_RE = re.compile(
    rf"\bo['\u2019]?clock\b|\bat (?:{_NUMBER_WORDS})"
    r"(?=\s*(?:[,.;!?]|$)|\s+(?:in the|tonight|before|after|and then)\b)",
    re.IGNORECASE,
)
# A walk, a ride or a drive, with "short" in front when the answer says so.
_TRAVEL_RE = re.compile(
    r"(?:\b(?P<short>short(?:er)?)[\s,-]+(?:\w+[\s-]+)?)?"
    r"\b(?P<word>walk(?:s|ed|ing)?|rid(?:e|es|ing)|rode|driv(?:e|es|ing)|drove)\b",
    re.IGNORECASE,
)
# What follows a "walk" that is a way of getting somewhere, not something to do.
_GOING_RE = re.compile(
    r"\s+(?:to|over to|from|away|between|distance|apart)\b", re.IGNORECASE
)


def _is_time(said: re.Match[str], start: time) -> bool:
    """True when a clock time in an answer is the start time, however it is
    written ("7pm", "7:00 PM", "19:00")."""
    word = (said["word"] or "").casefold()
    if word:
        return start.minute == 0 and start.hour == (0 if word == "midnight" else 12)
    hour = int(said["h"] or said["h24"])
    minute = int(said["m"] or said["m24"] or 0)
    if minute != start.minute:
        return False
    half = (said["half"] or "").casefold()
    if half:
        return 1 <= hour <= 12 and start.hour == hour % 12 + (12 if half == "p" else 0)
    # No am or pm: either half of the day will do, or the 24-hour clock.
    return start.hour == hour or (hour <= 12 and start.hour % 12 == hour % 12)


def _blank(text: str, start: int, end: int) -> str:
    """`text` with a stretch set aside, everything else where it was."""
    return text[:start] + "|" * (end - start) + text[end:]


def _area_labels(location: str) -> list[str]:
    """The area and each comma-separated part of it: the model is free to write
    only some of "Sector 29, Gurugram". A part with no letter in it is left
    out, as setting aside a bare number would hide it wherever it turned up."""
    area = _prompt_area(location)
    parts = [area, *(part.strip() for part in area.split(","))]
    return [part for part in parts if any(c.isalpha() for c in part)]


def _without_names(said: str, names: list[str], location: str) -> str:
    """The answer with the places' names and the area set aside, which may hold
    numbers and words of their own ("Cafe 1:00", "Marine Drive"). Everything
    else stays where it was."""
    # A name has to be as given. The area may be written in any letter case,
    # and only as whole words.
    patterns = [(name, re.escape(name), 0) for name in names if name]
    patterns += [
        (label, rf"(?<![^\W_]){re.escape(label)}(?![^\W_])", re.IGNORECASE)
        for label in _area_labels(location)
    ]
    # Longest first, so that a part never breaks up a longer match.
    for _, pattern, flags in sorted(patterns, key=lambda p: len(p[0]), reverse=True):
        said = re.sub(pattern, lambda found: "|" * len(found[0]), said, flags=flags)
    return said


def _wrong_travel(
    rest: str, stops: Sequence[Mapping[str, Any]], first_named_at: int
) -> bool:
    """True when an answer speaks of a walk or ride it may not. The connection,
    when one was sent, may be said once, after the first place is named: before
    that it reads as the way to the first place. `rest` is the answer with the
    names and the area set aside."""
    connection = _only_connection(stops)
    connection_said = False
    # "A walk" can be what a stop is for. Each such stop may be called one.
    walks_to_do = sum(
        _purpose(s.get("role"), s.get("primary_type"), s.get("start")) == "a walk"
        for s in stops
    )
    for said in _TRAVEL_RE.finditer(rest):
        kind = "walk" if said["word"].casefold().startswith("walk") else "ride"
        short = bool(said["short"])
        # Whether these words can be the connection, or a stop's own purpose.
        sent = (
            connection is not None
            and connection[0] == kind
            and (connection[1] or not short)
        )
        could_connect = (
            sent and not connection_said and said.start("word") > first_named_at
        )
        could_be_purpose = (
            kind == "walk"
            and not short
            and walks_to_do > 0
            and not _GOING_RE.match(rest, said.end())
        )
        # "Short" or "to ..." can only be the way somewhere; where either
        # reading fits, the purpose is used up first.
        if could_be_purpose:
            walks_to_do -= 1
        elif could_connect:
            connection_said = True
        else:
            return True
    return False


def _unusable(
    text: str, stops: Sequence[Mapping[str, Any]], location: str
) -> tuple[str, str] | None:
    """Why an intro cannot be used, as (reason, detail), or None when it can.

    Nothing from the prompt goes into the detail, which is logged.
    """

    def spaced(value: str) -> str:
        return " ".join(value.split())

    said = spaced(text)
    names = [spaced(s["name"]) for s in stops]
    missing = [str(i) for i, name in enumerate(names, 1) if name not in said]
    if missing:
        return "off_brief", f"does not name stop {', '.join(missing)} as given"
    # Each name after the one before it, so two places that share a name both
    # have to appear.
    found_at: list[int] = []
    after = 0
    for number, name in enumerate(names, 1):
        at = said.find(name, after)
        if at < 0:
            return "wrong_order", f"does not reach stop {number} in its turn"
        found_at.append(at)
        after = at + len(name)

    rest = _without_names(said, names, location)

    start = stops[0].get("start") if stops else None
    for clock in list(_CLOCK_RE.finditer(rest)):
        if start is None or not _is_time(clock, start):
            return "wrong_number", "gives a time other than the start"
        if len(found_at) > 1 and clock.start() > found_at[1]:
            return "late_start", "gives the start time after the second stop"
        rest = _blank(rest, clock.start(), clock.end())
    if any(c.isdigit() for c in rest):
        return "wrong_number", "has a number other than the start time"
    if _LENGTH_IN_WORDS_RE.search(rest) or _LOOSE_TIME_RE.search(rest):
        return "wrong_number", "gives a time or a length in words"
    if _wrong_travel(rest, stops, found_at[0] if found_at else 0):
        return "wrong_travel", "speaks of a walk or ride that was not sent, or twice"
    return None


async def generate_quest_narrative(
    location: str,
    occasion: str,
    cost_estimate: str,
    people: int,
    stop_summaries: Sequence[Mapping[str, Any]],
    day_part: str | None = None,
    day_name: str | None = None,
) -> str:
    """Return the one to three sentences that open a quest.

    stop_summaries: the facts about each stop, in order. "name" is required;
    "role" (TemplateStop.role), "primary_type", "start" (a time; only the first
    stop's is sent), "travel_to_next_minutes" and "travel_mode" are used when
    known. A fact that
    is missing is left out of the prompt. cost_estimate is used only by the
    fallback sentence.
    day_part: "morning" | "afternoon" | "evening" | "night" when known, so the
    text does not call a morning plan a night out.
    day_name: "New Year's Eve" and the like, on the few days that have a name.
    Falls back to a heuristic string when no model is configured or its
    answer cannot be used.
    """
    stop_names = [s["name"] for s in stop_summaries]
    model = configured_text_model()
    if model is None:
        return _fallback_narrative(location, occasion, cost_estimate, stop_names, day_part)

    # The intro is a nicety: whatever goes wrong in writing it, the quest still
    # gets its template sentence.
    status = None
    try:
        prompt = _intro_prompt(
            location, occasion, people, stop_summaries, day_part, day_name
        )
        reply = await ask_model(
            model, prompt, NARRATIVE_MAX_TOKENS, NARRATIVE_TIMEOUT_SECONDS
        )
        status = reply.status
        if reply.problem is None and len(reply.text) > NARRATIVE_MAX:
            reply = ModelReply(
                problem="too_long",
                status=status,
                detail=f"{len(reply.text)} characters, limit {NARRATIVE_MAX}",
            )
        if reply.problem is None:
            if why := _unusable(reply.text, stop_summaries, location):
                reply = ModelReply(problem=why[0], status=status, detail=why[1])
    except Exception as exc:  # noqa: BLE001 - a quest must not fail over this
        # Only the type: a message could quote a place name or the answer.
        reply = ModelReply(
            problem="internal_error", status=status, detail=type(exc).__name__
        )
    if reply.problem:
        _log_fallback("narrative", reply)
        return _fallback_narrative(location, occasion, cost_estimate, stop_names, day_part)
    return reply.text
