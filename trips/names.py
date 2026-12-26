"""State names and the rule that makes different spellings of a place name equal."""

import re
import unicodedata

# fmt: off
STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
# fmt: on
STATE_CODES = set(STATES.values())
WORDS = {"st": "saint", "ste": "sainte", "mt": "mount", "ft": "fort"}
NICKNAMES = {
    "nyc": "newyork",
    "la": "losangeles",
    "sf": "sanfrancisco",
    "dc": "washington",
    "vegas": "lasvegas",
    "philly": "philadelphia",
}


def name_key(name: str) -> str:
    """Reduce a name so that spellings match: 'St. Louis' = 'Saint Louis', 'Mc Graw' = 'McGraw'."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.split(r"[\s.\-]+", ascii_name)
    if len(words) > 1:
        words[0] = {"n": "north", "s": "south", "e": "east", "w": "west"}.get(words[0], words[0])
    return re.sub(r"[^a-z0-9]", "", "".join(WORDS.get(word, word) for word in words))


def state_code(text: str) -> str | None:
    text = re.sub(r"\s+", " ", text.replace(".", "")).strip()
    return text.upper() if text.upper() in STATE_CODES else STATES.get(text.lower())
