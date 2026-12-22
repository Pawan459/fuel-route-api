import pytest

from trips.errors import PlaceError
from trips.places import resolve

pytestmark = pytest.mark.usefixtures("places")


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Springfield, IL", "Springfield, IL"),
        ("springfield,  missouri", "Springfield, MO"),
        ("Springfield MO", "Springfield, MO"),
        ("Springfield, MO, USA", "Springfield, MO"),
        ("Springfield Illinois United States", "Springfield, IL"),
        ("St. Louis, MO", "Saint Louis, MO"),
        ("New York", "New York, NY"),
        ("New York City, NY", "New York, NY"),
        ("New York New York", "New York, NY"),
        ("Fort Washington", "Fort Washington, PA"),
        ("Dallas", "Dallas, TX"),  # the hamlet in Alabama does not make it ambiguous
        ("Dallas, AL", "Dallas, AL"),
    ],
)
def test_finds(text, label):
    assert resolve(text, "start").label == label


def test_coordinates():
    place = resolve(" 32.78 , -96.80 ", "start")
    assert (place.lat, place.lon) == (32.78, -96.8)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Nowhereville, TX", "place_not_found"),
        ("???", "place_not_found"),
        ("Toronto, ON", "outside_usa"),
        ("London, England", "outside_usa"),
        ("51.5, -0.12", "outside_usa"),
        ("999, 999", "outside_usa"),
        ("Springfield", "ambiguous_place"),
        ("Midway, GA", "ambiguous_place"),
    ],
)
def test_refuses(text, code):
    with pytest.raises(PlaceError) as error:
        resolve(text, "finish")
    assert error.value.code == code
    assert error.value.extra["field"] == "finish"


def test_an_option_of_an_ambiguous_place_can_be_used_as_input():
    with pytest.raises(PlaceError) as error:
        resolve("Midway, GA", "start")
    options = error.value.extra["options"]
    assert [option["county"] for option in options] == ["Baker", "Hall"]
    assert resolve(options[1]["coordinates"], "start").lat == 34.0
