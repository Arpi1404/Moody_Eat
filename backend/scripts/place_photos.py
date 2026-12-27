"""See the photos Google has of a place, and check the ones we chose.

Usage
-----
    # Every photo of a place, with its mark and a link. Open the links, choose
    # one, and write its mark into `curated/photos.py`.
    python -m scripts.place_photos ChIJTd2Q2kUZDTkRNh1SXWzVGoo

    # Does Google still list the photos we chose?
    python -m scripts.place_photos

Nothing here is billed: Place Details costs nothing when `photos` is all it is
asked for, and the pictures are looked at on Google Maps itself. Uses the same
`GOOGLE_PLACES_API_KEY` as the API (read from `backend/.env`).

Exit codes: 0 all is well, 1 a chosen photo has gone, 2 Google could not be asked.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import httpx

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from curated.photos import CHOSEN_PHOTOS  # noqa: E402
from curated_quests import CURATED_CITIES  # noqa: E402
from scripts.verify_curated import _DETAILS_URL  # noqa: E402  (reads backend/.env)
from services.place_photo_service import photo_mark  # noqa: E402


def _photos(client: httpx.Client, place_id: str) -> list[dict[str, Any]]:
    res = client.get(
        _DETAILS_URL.format(place_id=place_id),
        headers={
            "X-Goog-Api-Key": os.environ["GOOGLE_PLACES_API_KEY"],
            "X-Goog-FieldMask": "photos",
        },
    )
    res.raise_for_status()
    return res.json().get("photos") or []


def _show(client: httpx.Client, place_id: str) -> None:
    chosen = CHOSEN_PHOTOS.get(place_id, ())
    for photo in _photos(client, place_id):
        mark = photo_mark(photo)
        author = (photo.get("authorAttributions") or [{}])[0].get("displayName", "?")
        print(
            f"{mark}  {photo['widthPx']}x{photo['heightPx']} by {author}"
            f"{'  <- chosen' if mark in chosen else ''}\n    {photo.get('googleMapsUri', '(no link)')}"
        )


def _check(client: httpx.Client) -> int:
    names = {
        stop.place.provider_id: stop.place.name
        for city in CURATED_CITIES
        for quest in city.quests
        for stop in quest.stops
    }
    gone = unknown = 0
    for place_id, chosen in CHOSEN_PHOTOS.items():
        place = f"{names.get(place_id, '?')} ({place_id})"
        try:
            listed = {photo_mark(photo) for photo in _photos(client, place_id)}
        except httpx.HTTPError as exc:
            unknown += 1
            print(f"{place}: could not ask Google. {exc}")
            continue
        if chosen[0] in listed:
            continue
        gone += 1
        if listed.intersection(chosen):
            now = "the next choice"
        else:
            now = "Google's first photo" if listed else "no photo, as Google lists none"
        print(f"{place}: the photo we chose has gone, it shows {now}")
    there = len(CHOSEN_PHOTOS) - gone - unknown
    print(f"{there} of {len(CHOSEN_PHOTOS)} chosen photos are still on Google.")
    if unknown:
        return 2
    return 1 if gone else 0


def main() -> int:
    if not os.environ.get("GOOGLE_PLACES_API_KEY"):
        print("GOOGLE_PLACES_API_KEY is not set.", file=sys.stderr)
        return 2
    with httpx.Client(timeout=10.0) as client:
        if len(sys.argv) == 1:
            return _check(client)
        try:
            for place_id in sys.argv[1:]:
                _show(client, place_id)
        except httpx.HTTPError as exc:
            print(f"Could not ask Google. {exc}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
