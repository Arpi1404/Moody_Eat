"""See what the configured text model writes for a set of hand-made plans.

Usage, from backend/
--------------------
    python -m scripts.sample_intros            # all ten plans
    python -m scripts.sample_intros 1 4        # only these
    python -m scripts.sample_intros --facts    # what would be sent; no calls

Reads TEXT_MODEL_URL, TEXT_MODEL_NAME and TEXT_MODEL_API_KEY as the app does,
and sends one real request per plan, which the provider may charge for. No
Google calls: the places and their facts are written out below. For each
answer it prints whether the app would use it, and how far it kept the rules
the app does not check. Run it after changing the prompt or the model. The key
is never printed.
"""

from __future__ import annotations

import asyncio
import re
import sys
import time as clock
from datetime import time
from pathlib import Path
from typing import Any

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from models import NARRATIVE_MAX  # noqa: E402
from services import place_blurbs_service as blurbs  # noqa: E402

# Free tiers allow only a few requests a minute.
_PAUSE_SECONDS = 7.0


def _stop(
    name: str,
    role: str,
    primary_type: str | None,
    start: str,
    end: str,
    travel: tuple[int, str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "role": role,
        "primary_type": primary_type,
        "start": time.fromisoformat(start),
        "end": time.fromisoformat(end),
        "travel_to_next_minutes": travel[0] if travel else None,
        "travel_mode": travel[1] if travel else None,
    }


def _plan(
    label: str,
    occasion: str,
    day_part: str,
    people: int,
    cost: str,
    area: str,
    stops: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "label": label,
        # As quest_generator calls generate_quest_narrative. The cost reaches
        # only the fallback sentence, never the model.
        "args": {
            "location": area,
            "occasion": occasion,
            "cost_estimate": cost,
            "people": people,
            "stop_summaries": stops,
            "day_part": day_part,
        },
    }


PLANS = [
    _plan(
        "date, evening, 2 stops", "date", "evening", 2, "mid", "Jubilee Hills",
        [
            _stop("The BougainVillea Hyderabad", "meal", "restaurant",
                  "19:00", "20:30", (5, "walking")),
            _stop("Sobremesa by ROAST", "dessert", "cafe", "20:35", "21:40"),
        ],
    ),
    _plan(
        "date, night, 1 stop", "date", "night", 2, "splurge", "Riverside",
        [_stop("Olive & Thyme", "meal", "italian_restaurant", "20:30", "22:00")],
    ),
    _plan(
        "friends, night, 3 stops", "friends", "night", 5, "mid", "Old Town",
        [
            _stop("Strike Lanes", "activity", "bowling_alley",
                  "20:00", "21:15", (12, "driving")),
            _stop("Biryani Darbar", "meal", "indian_restaurant",
                  "21:27", "22:40", (6, "walking")),
            _stop("Corner Pub", "drinks", "pub", "22:46", "00:15"),
        ],
    ),
    _plan(
        "friends, afternoon, 4 stops", "friends", "afternoon", 4, "cheap",
        "Lake View",
        [
            _stop("City Art House", "activity", "art_gallery",
                  "13:00", "14:00", (9, "walking")),
            _stop("Dosa Junction", "meal", "south_indian_restaurant",
                  "14:09", "15:09", (14, "driving")),
            _stop("Lumbini Park", "walk", "park",
                  "15:23", "16:38", (4, "walking")),
            _stop("Scoops 'n' Sundaes", "dessert", "ice_cream_shop",
                  "16:42", "18:30"),
        ],
    ),
    _plan(
        "solo, morning, 1 stop", "solo", "morning", 1, "cheap", "Gandhi Nagar",
        [_stop("Third Wave Coffee", "coffee", "coffee_shop", "09:00", "10:15")],
    ),
    _plan(
        "solo, afternoon, 3 stops, no area", "solo", "afternoon", 1, "mid",
        "your area",
        [
            _stop("State Museum", "sight", "museum",
                  "14:00", "15:30", (7, "walking")),
            _stop("PageTurner Books & Cafe", "quiet", "book_store",
                  "15:37", "16:37", (18, "driving")),
            _stop("Sunset Point", "walk", None, "16:55", "17:55"),
        ],
    ),
    _plan(
        "family, morning, 2 stops, long name", "family", "morning", 4, "mid",
        "Green Park",
        [
            _stop("Nehru Zoological Park", "activity", "zoo",
                  "09:30", "11:45", (22, "driving")),
            _stop(
                "Sri Venkateswara Grand Udupi Pure Vegetarian Family Restaurant "
                "and Sweet House",
                "meal", "vegetarian_restaurant", "12:07", "12:45"),
        ],
    ),
    _plan(
        "family, evening, 4 stops", "family", "evening", 5, "splurge",
        "Central Market",
        [
            _stop("The Toy Library", "activity", "tourist_attraction",
                  "16:30", "17:30", (3, "walking")),
            _stop("Charminar", "activity", "historical_landmark",
                  "17:33", "18:30", (10, "walking")),
            _stop("Shah Ghouse Hotel & Restaurant", "meal", "restaurant",
                  "18:40", "20:10", (8, "driving")),
            _stop("Karachi Bakery", "dessert", "bakery", "20:18", "21:30"),
        ],
    ),
    _plan(
        "friends, evening, 3 stops, all short walks", "friends", "evening", 3,
        "mid", "Sector 29, Gurugram, Haryana, India",
        [
            _stop("Game Yard", "activity", "video_arcade",
                  "17:30", "18:45", (4, "walking")),
            _stop("Tandoor House", "meal", "north_indian_restaurant",
                  "19:00", "20:20", (6, "walking")),
            _stop("The Hop Room", "drinks", "pub", "20:26", "21:45"),
        ],
    ),
    _plan(
        "date, afternoon, 3 stops, all rides", "date", "afternoon", 2, "mid",
        "Koramangala 5th Block, Bengaluru",
        [
            _stop("Leaf & Ladle", "meal", "restaurant",
                  "13:00", "14:15", (18, "driving")),
            _stop("Clay Studio Gallery", "sight", "art_gallery",
                  "14:33", "15:35", (12, "driving")),
            _stop("Meadow Park", "walk", "park", "15:47", "16:50"),
        ],
    ),
]


def measure(text: str, stop_names: list[str]) -> dict[str, Any]:
    """How far an answer kept the rules, whether or not the app checks them."""
    said = " ".join(text.split())
    rest = said
    for name in sorted(stop_names, key=len, reverse=True):
        rest = rest.replace(name, "NAME")
    places = [said.find(name) for name in stop_names]

    def found(words: tuple[str, ...]) -> list[str]:
        return [w for w in words if re.search(rf"\b{re.escape(w)}", rest, re.I)]

    return {
        "words": len(said.split()),
        "sentences": len(re.findall(r"[.!?](?=\s|$)", rest)),
        "names_once": all(said.count(name) == 1 for name in stop_names),
        "in_order": -1 not in places and places == sorted(places),
        "advert_words": found(blurbs.ADVERT_WORDS),
        "banned_words": found(("outing", "plan", "stop", "budget")),
        # To be read against the facts: only the start time may be a number.
        "numbers": re.findall(r"\d+(?:[:.]\d+)?", rest),
        "marks": sorted({c for c in rest if c in '!?"“”'}),
    }


async def _run(numbers: list[int]) -> int:
    model = blurbs.configured_text_model()
    if model is None:
        print("Not configured: see python -m scripts.check_text_model")
        return 2
    used = 0
    for position, number in enumerate(numbers):
        if position:
            await asyncio.sleep(_PAUSE_SECONDS)
        plan = PLANS[number - 1]
        args = plan["args"]
        names = [s["name"] for s in args["stop_summaries"]]
        began = clock.monotonic()
        reply = await blurbs.ask_model(
            model,
            blurbs._intro_prompt(
                args["location"], args["occasion"], args["people"],
                args["stop_summaries"], args["day_part"],
            ),
            blurbs.NARRATIVE_MAX_TOKENS,
            blurbs.NARRATIVE_TIMEOUT_SECONDS,
        )
        took = clock.monotonic() - began
        problem = reply.problem
        if problem is None and len(reply.text) > NARRATIVE_MAX:
            problem = "too_long"
        why = reply.detail
        if problem is None:
            refused = blurbs._unusable(
                reply.text, args["stop_summaries"], args["location"]
            )
            if refused:
                problem, why = refused
        print(f"\n{number}. {plan['label']}  ({took:.1f}s)")
        if reply.text:
            print(reply.text)
            print(measure(reply.text, names))
        if problem:
            print(f"NOT USED: {problem} status={reply.status} {why}")
        else:
            used += 1
    print(f"\n{used} of {len(numbers)} answers would be used.")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--facts"]:
        for number in [int(a) for a in argv[1:]] or range(1, len(PLANS) + 1):
            args = PLANS[number - 1]["args"]
            prompt = blurbs._intro_prompt(
                args["location"], args["occasion"], args["people"],
                args["stop_summaries"], args["day_part"],
            )
            print(f"\n== {number}\n" + prompt.split("\nFacts:\n\n")[1])
        return 0
    numbers = [int(a) for a in argv] or list(range(1, len(PLANS) + 1))
    return asyncio.run(_run(numbers))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
