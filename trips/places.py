"""Turn what a person types into a position, without a network call."""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from django.conf import settings

from .errors import PlaceError
from .geo import in_usa
from .models import Place
from .names import NICKNAMES, name_key, state_code

NUMBER = r"[-+]?\d+(?:\.\d+)?"
COORDINATES = re.compile(rf"\s*({NUMBER})\s*,\s*({NUMBER})\s*")
COUNTRY_OR_ZIP = re.compile(
    r"([\s,]+(usa|us|u\.s\.a?\.?|united states( of america)?|\d{5}(-\d{4})?))+$", re.I
)
GENERIC_ENDING = re.compile(r"\s+(city|township|national park)$", re.I)
HELP = "Use 'City, ST' (for example 'Dallas, TX') or 'latitude,longitude'."


@dataclass(frozen=True)
class Location:
    label: str
    lat: float
    lon: float
    note: str = ""  # says which place was used when the name fits several
    alternatives: tuple[dict[str, Any], ...] = ()


def find_places(name: str, state: str | None) -> list[Place]:
    """Places with this name. Real towns win over neighbourhoods and hamlets of the same name."""
    for candidate in (name, GENERIC_ENDING.sub("", name)):
        key = name_key(candidate)
        found = Place.objects.filter(key=NICKNAMES.get(key, key))
        if state:
            found = found.filter(state=state)
        places = list(found.order_by("-official", "-population", "state", "county"))
        if places:
            return [p for p in places if p.official] or places
    return []


def split_state(text: str) -> tuple[str, str | None]:
    """'Dallas, Texas', 'Dallas TX' and 'Dallas' give ('Dallas', 'TX' or None)."""
    if "," in text:
        name, _, state = text.rpartition(",")
        code = state_code(state)
        if code is None:
            raise PlaceError(f"'{state.strip()}' is not a US state. {HELP}", "outside_usa")
        return name.strip(), code
    words = text.split()
    for count in (3, 2, 1):  # 'District of Columbia', 'New York', 'Texas'
        code = state_code(" ".join(words[-count:])) if len(words) > count else None
        if code:
            return " ".join(words[:-count]), code
    return text, None


def resolve(text: str, field: str) -> Location:
    """Return the one place that the text names, or raise PlaceError with a way forward.

    `field` is the name of the input, so that the caller knows which one to correct.
    """
    try:
        return _resolve(text)
    except PlaceError as error:
        error.extra["field"] = field
        raise


@lru_cache(maxsize=4096)
def _resolve(text: str) -> Location:
    if match := COORDINATES.fullmatch(text):
        lat, lon = float(match[1]), float(match[2])
        if not in_usa(lat, lon):
            raise PlaceError(f"{lat},{lon} is not inside the USA.", "outside_usa")
        return Location(f"{lat},{lon}", lat, lon)

    text = COUNTRY_OR_ZIP.sub("", text.strip(" ,'\""))
    name, state = split_state(text)
    # 'Fort Washington' looks like a town called Fort in Washington state; then try it whole.
    places = find_places(name, state) or ([] if "," in text else find_places(text, None))
    # New York and Washington mean the city. Maine is not the hamlet of that name in Wisconsin.
    if state_code(text) and not (places and places[0].population > 500_000):
        raise PlaceError(f"'{text}' is a state. Name a city in it. {HELP}", "place_not_found")
    if not places:
        raise PlaceError(f"No US place called '{text}' was found. {HELP}", "place_not_found")
    place, others = places[0], places[1:]
    if not others:
        return Location(str(place), place.lat, place.lon)
    if place.population < max(settings.DOMINANT_RATIO * others[0].population, 1):
        raise PlaceError(
            f"'{text}' matches {len(places)} places, and none is far larger than the rest. "
            "Add the state if it is missing, or use the coordinates of one of the options.",
            "ambiguous_place",
            options=[option(p) for p in places],
        )
    note = (
        f"'{text}' matches {len(places)} places. {place} was used: it has {place.population:,} "
        f"people, the next largest has {others[0].population:,}. Add the state to choose another."
    )
    return Location(str(place), place.lat, place.lon, note, tuple(option(p) for p in others))


def option(place: Place) -> dict[str, Any]:
    """One entry of a list of choices. `coordinates` can be used as the start or the finish."""
    return {
        "name": str(place),
        "county": place.county,
        "population": place.population,
        "coordinates": f"{place.lat},{place.lon}",
    }
