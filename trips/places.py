"""Turn what a person types into a position, without a network call."""

import re
from dataclasses import dataclass

from .errors import PlaceError
from .geo import in_usa
from .models import Place
from .names import name_key, state_code

NUMBER = r"[-+]?\d+(?:\.\d+)?"
COORDINATES = re.compile(rf"\s*({NUMBER})\s*,\s*({NUMBER})\s*")
COUNTRY = re.compile(r"[\s,]+(usa|us|u\.s\.a?\.?|united states(?: of america)?)\s*$", re.I)
GENERIC_ENDING = re.compile(r"\s+(city|township|national park)$", re.I)
HELP = "Use 'City, ST' (for example 'Dallas, TX') or 'latitude,longitude'."


@dataclass(frozen=True)
class Location:
    label: str
    lat: float
    lon: float


def find_places(name: str, state: str | None) -> list[Place]:
    """Places with this name. Real towns win over neighbourhoods and hamlets of the same name."""
    for candidate in (name, GENERIC_ENDING.sub("", name)):
        found = Place.objects.filter(key=name_key(candidate))
        if state:
            found = found.filter(state=state)
        places = list(found.order_by("-official", "state", "county"))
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


def _resolve(text: str) -> Location:
    if match := COORDINATES.fullmatch(text):
        lat, lon = float(match[1]), float(match[2])
        if not in_usa(lat, lon):
            raise PlaceError(f"{lat},{lon} is not inside the USA.", "outside_usa")
        return Location(f"{lat},{lon}", lat, lon)

    text = COUNTRY.sub("", text.strip())
    name, state = split_state(text)
    # 'Fort Washington' looks like a town called Fort in Washington state; then try it whole.
    places = find_places(name, state) or ([] if "," in text else find_places(text, None))
    if not places:
        raise PlaceError(f"No US place called '{text}' was found. {HELP}", "place_not_found")
    if len(places) > 1:
        raise PlaceError(
            f"'{text}' matches {len(places)} places. Add the state, or use coordinates.",
            "ambiguous_place",
            options=[
                {"name": str(p), "county": p.county, "coordinates": f"{p.lat},{p.lon}"}
                for p in places
            ],
        )
    place = places[0]
    return Location(str(place), place.lat, place.lon)
