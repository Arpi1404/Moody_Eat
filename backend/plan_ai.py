"""Two things a text model is asked while a plan is built (a trial).

known_for(): what an area is known for, as place names. The caller looks each
name up on Google and drops any that Google cannot confirm, so a name the
model made up never reaches a plan.

review(): a read of the finished plan the way someone who knows the city would
read it. For each stop: keep it, swap it, or leave it out. The caller rebuilds
the plan by its own rules with that advice, so opening hours, distances and
meal hours are still the rules' to decide.

Both are switched on by settings (PLAN_AI_KNOWN_FOR, PLAN_AI_REVIEW) and both
answer "nothing to say" when the model is not configured, is slow, fails or
answers with something that cannot be read. Nothing about the visitor is sent:
the area's name, the kind of outing, the hour, and places Google returned.
"""

from __future__ import annotations

import json
import logging
import re
import time as clock
from dataclasses import dataclass
from typing import Any, Sequence

from config import get_settings
from services.place_blurbs_service import _prompt_area, ask_model, configured_text_model

logger = logging.getLogger(__name__)

# Names asked for, and how many of them are looked up on Google (each lookup
# is a paid Text Search).
KNOWN_FOR_MAX = 4
KNOWN_FOR_LOOKUPS = 3
# Other places shown to the model for each stop.
ALTERNATIVES_PER_STOP = 5

_KNOWN_FOR_TOKENS = 700
_REVIEW_TOKENS = 1_500
_NAME_MAX = 70
_REASON_MAX = 140
_WHY_MAX = 90

# What an area is known for changes slowly, and the answer is the model's own
# words, not Google's, so it may be kept: a day, per area, outing and hour.
_KNOWN_FOR_TTL_S = 24 * 60 * 60
_KNOWN_FOR_KEEP = 500
_known_for_cache: dict[tuple[str, str, str], tuple[float, tuple[str, ...]]] = {}

_OUTINGS = {
    "date": "a date",
    "friends": "an outing with friends",
    "family": "a family outing with children",
    "solo": "a few hours on their own",
}


# What "suits this outing" means, said outright: asked only for what an area
# is known for, the model named a tiffin room and a canteen for a date's
# dinner (second trial: Chutneys, Saravana Bhavan).
_SUITS = {
    "date": (
        "For a date that is somewhere two people would choose to sit and talk or walk "
        "together: not a canteen, a tiffin room, a food court, a fast-food counter or a mall."
    ),
    "friends": "For friends that is somewhere a group goes to eat, drink or do something together.",
    "family": (
        "For a family that is somewhere children are welcome and have something to do: "
        "not a bar, a pub or a club."
    ),
    "solo": (
        "For someone on their own that is somewhere good to be alone: a walk, a cafe to "
        "sit in, a gallery, a bookshop."
    ),
}


def _json_in(text: str) -> Any:
    """The JSON object in a reply, whatever is written around it. None when
    there is none: a reply in prose is "nothing to say"."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except ValueError:
        return None


def _one_line(value: object, limit: int) -> str:
    return " ".join(str(value).split())[:limit].strip() if isinstance(value, str) else ""


def _known_for_prompt(area: str, outing: str, hour: str, day_part: str, suits: str = "") -> str:
    return (
        f"You know {area} well. Someone is planning {outing} there, starting around "
        f"{hour} ({day_part}).\n"
        f"Name up to {KNOWN_FOR_MAX} specific places in {area}, or within about 2 km of "
        "it, that people who live there would say the area is known for and that suit "
        "this outing at that hour. A beach, a lake, a promenade, a park, a landmark, a "
        "street or market people walk, or a restaurant, cafe or bar that is an "
        "institution there.\n"
        + (f"{suits}\n" if suits else "")
        + "Rules:\n"
        "- Real places, named as on Google Maps.\n"
        "- No chains, no hotels, no places of worship.\n"
        "- Most important first.\n"
        "- If you are not sure of any, answer with an empty list. Do not guess.\n"
        'Answer with JSON only: {"places": ["name", "name"]}'
    )


async def known_for(
    *, area: str, occasion: str, hour: str, day_part: str
) -> tuple[str, ...]:
    """Names of places the area is known for, most important first. Empty when
    the question is switched off, cannot be asked, or was not answered."""
    settings = get_settings()
    if not settings.plan_ai_known_for:
        return ()
    area = _prompt_area(area)
    model = configured_text_model()
    if not area or model is None:
        return ()
    key = (area.casefold(), occasion, day_part)
    now = clock.monotonic()
    kept = _known_for_cache.get(key)
    if kept is not None and kept[0] > now:
        return kept[1]

    outing = _OUTINGS.get(occasion, "an outing")
    reply = await ask_model(
        model,
        _known_for_prompt(area, outing, hour, day_part, _SUITS.get(occasion, "")),
        _KNOWN_FOR_TOKENS,
        settings.plan_ai_timeout_seconds,
    )
    took_ms = round((clock.monotonic() - now) * 1000)
    if reply.problem is not None:
        logger.warning("plan_ai_known_for_unanswered reason=%s ms=%d", reply.problem, took_ms)
        return ()
    data = _json_in(reply.text)
    listed = data.get("places") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        logger.warning("plan_ai_known_for_unanswered reason=unreadable")
        return ()
    names: list[str] = []
    for item in listed:
        name = _one_line(item, _NAME_MAX)
        if len(name) >= 3 and name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    answer = tuple(names[:KNOWN_FOR_MAX])
    if len(_known_for_cache) >= _KNOWN_FOR_KEEP:
        _known_for_cache.clear()
    _known_for_cache[key] = (now + _KNOWN_FOR_TTL_S, answer)
    logger.info("plan_ai_known_for names=%d ms=%d", len(answer), took_ms)
    return answer


@dataclass(frozen=True)
class PlanStop:
    """One stop as the model sees it. `ref` is ours ("2"), never Google's id."""

    role: str
    name: str
    kind: str
    rating: float | None
    reviews: int | None
    start: str
    end: str
    # From the stop before it, or from the spot that was searched.
    metres: int | None
    # Google's price level, 0 (free) to 4 (very expensive), when it gives one.
    price_level: int | None = None
    # What people come to the area for: the review is told to leave it be.
    known_for: bool = False
    alternatives: Sequence["PlanStop"] = ()
    ref: str = ""


@dataclass(frozen=True)
class Verdict:
    """What to do with the stop at `index` (0-based)."""

    index: int
    action: str  # "keep", "swap" or "drop"
    # Position in that stop's alternatives, for a swap that names one.
    alternative: int | None = None
    reason: str = ""
    # One line on why the place fits, when kept: the model's own words, which
    # nothing can check, so they go to the trial's notes and not to visitors.
    why: str = ""


def _stop_line(stop: PlanStop) -> str:
    rated = (
        f"{stop.rating:.1f} stars ({stop.reviews} reviews)"
        if stop.rating is not None and stop.reviews is not None
        else "no rating"
    )
    where = f", {stop.metres} m away" if stop.metres is not None else ""
    when = f", {stop.start}-{stop.end}" if stop.start else ""
    price = f", price {stop.price_level} of 4" if stop.price_level else ""
    known = " | known for" if stop.known_for else ""
    return f"{stop.name} | {stop.kind} | {rated}{price}{when}{where}{known}"


def _review_prompt(
    area: str, outing: str, day: str, hour: str, budget: str, stops: Sequence[PlanStop]
) -> str:
    lines: list[str] = []
    for number, stop in enumerate(stops, start=1):
        lines.append(f"{number}. [{stop.role}] {_stop_line(stop)}")
        for letter, other in zip("abcdefgh", stop.alternatives):
            lines.append(f"   {number}{letter}. {_stop_line(other)}")
    plan = "\n".join(lines)
    return (
        f"You know {area} well. Below is a plan for {outing} there on a {day}, starting "
        f"{hour}, on a {budget} budget. Under each stop are other places it could be "
        "instead, all about as near. Each distance is from the stop before it (for the "
        "first stop, from the middle of the area).\n"
        "Read it as a friend who lives there would. Most plans need little or no "
        "change: when in doubt, keep.\n"
        "For each stop choose one:\n"
        '- "keep": it is fine.\n'
        '- "swap": the stop is right but this place is wrong for it. Put the number of '
        'the alternative to use in "with" (for example "2b"), or null if none of them '
        "is better.\n"
        '- "drop": only for a film that would end after 23:00, or a stop that is more '
        "than 2 km from the one before it. Never the meal, and never a stop that comes "
        "before the meal. Anything else that is wrong is a swap.\n"
        "Swap a stop only for a reason a local would give at once:\n"
        "- it is a chain or a counter where a proper place is wanted;\n"
        "- it is not what its label says (a shop, a hall, a private garden);\n"
        "- it is inside or part of the stop before it, so it is the same place twice;\n"
        "- an alternative is the place this area is known for.\n"
        "Do not swap a place only because another is more famous, and never for one "
        'that is further away. Never swap or drop a stop marked "known for": a beach, '
        "a lake, a promenade or a landmark is what people come for.\n"
        'Give the reason in a few words in "reason".\n'
        'For a stop you keep, "why" is one short plain line on why this place fits, '
        "saying only what you are sure is true of it, with no commas and no praise "
        'words; leave it "" if you know nothing particular about the place.\n\n'
        f"{plan}\n\n"
        "Answer with JSON only:\n"
        '{"stops": [{"stop": 1, "action": "keep", "with": null, "reason": "", "why": ""}]}'
    )


def _verdicts(data: Any, stops: Sequence[PlanStop]) -> list[Verdict] | None:
    listed = data.get("stops") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        return None
    found: dict[int, Verdict] = {}
    for item in listed:
        if not isinstance(item, dict):
            continue
        number = item.get("stop")
        if isinstance(number, bool) or not isinstance(number, int):
            continue
        index = number - 1
        if not 0 <= index < len(stops) or index in found:
            continue
        action = item.get("action")
        if action not in ("keep", "swap", "drop"):
            continue
        alternative: int | None = None
        named = item.get("with")
        if action == "swap" and isinstance(named, str):
            match = re.fullmatch(rf"\s*{number}\s*([a-h])\s*\.?\s*", named.casefold())
            position = "abcdefgh".index(match.group(1)) if match else -1
            # A place that was not in the list is not a place: swap for
            # whatever the rules pick next.
            if 0 <= position < len(stops[index].alternatives):
                alternative = position
        why = _one_line(item.get("why"), _WHY_MAX).replace(",", "").rstrip(".") if action == "keep" else ""
        found[index] = Verdict(
            index=index,
            action=action,
            alternative=alternative,
            reason=_one_line(item.get("reason"), _REASON_MAX),
            why=why,
        )
    return [found[i] for i in sorted(found)]


async def review(
    *,
    area: str,
    occasion: str,
    day: str,
    hour: str,
    budget: str,
    stops: Sequence[PlanStop],
) -> list[Verdict]:
    """What a local would change in a plan. Empty when the review is switched
    off, cannot be asked, or was not answered: the plan stays as it is."""
    settings = get_settings()
    if not settings.plan_ai_review or len(stops) < 2:
        return []
    area = _prompt_area(area)
    model = configured_text_model()
    if not area or model is None:
        return []
    began = clock.monotonic()
    reply = await ask_model(
        model,
        _review_prompt(area, _OUTINGS.get(occasion, "an outing"), day, hour, budget, stops),
        _REVIEW_TOKENS,
        settings.plan_ai_timeout_seconds,
    )
    took_ms = round((clock.monotonic() - began) * 1000)
    if reply.problem is not None:
        logger.warning("plan_ai_review_unanswered reason=%s ms=%d", reply.problem, took_ms)
        return []
    verdicts = _verdicts(_json_in(reply.text), stops)
    if verdicts is None:
        logger.warning("plan_ai_review_unanswered reason=unreadable")
        return []
    logger.info(
        "plan_ai_review stops=%d swap=%d drop=%d ms=%d",
        len(stops),
        sum(v.action == "swap" for v in verdicts),
        sum(v.action == "drop" for v in verdicts),
        took_ms,
    )
    return verdicts
