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
        ("N. Platte, NE", "North Platte, NE"),
        ("New York", "New York, NY"),
        ("New York City, NY", "New York, NY"),
        ("NYC", "New York, NY"),
        ("Dallas, TX 75201", "Dallas, TX"),
        ("Dallas, TX 75201-1234, USA", "Dallas, TX"),
        ("Dallas, TX,", "Dallas, TX"),
        ('"Dallas, TX"', "Dallas, TX"),
        ("New York New York", "New York, NY"),
        ("Fort Washington", "Fort Washington, PA"),
        ("Dallas", "Dallas, TX"),  # the hamlet in Alabama does not make it ambiguous
        ("Dallas, AL", "Dallas, AL"),
        ("Tenfold", "Tenfold, OH"),  # 50,000 people against 5,000: ten times is enough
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
        ("Maine", "place_not_found"),  # a state, and a hamlet in Wisconsin
        ("Toronto, ON", "outside_usa"),
        ("London, England", "outside_usa"),
        ("51.5, -0.12", "outside_usa"),
        ("999, 999", "outside_usa"),
        ("Springfield", "ambiguous_place"),  # 169,954 people against 113,330
        ("Almost", "ambiguous_place"),  # 49,999 against 5,000 is just under ten times
        ("Midway, GA", "ambiguous_place"),
    ],
)
def test_refuses(text, code):
    with pytest.raises(PlaceError) as error:
        resolve(text, "finish")
    assert error.value.code == code
    assert error.value.extra["field"] == "finish"


def test_uses_the_dominant_place_and_says_so():
    boston = resolve("Boston", "start")
    assert boston.label == "Boston, MA"
    assert "Boston, MA was used" in boston.note
    assert "666,442" in boston.note and "1,520" in boston.note
    assert [place["name"] for place in boston.alternatives] == ["Boston, GA", "Boston, IN"]


def test_a_name_with_a_state_needs_no_note():
    boston = resolve("Boston, GA", "start")
    assert (boston.label, boston.note, boston.alternatives) == ("Boston, GA", "", ())


def test_options_start_with_the_largest():
    with pytest.raises(PlaceError) as error:
        resolve("Springfield", "start")
    options = error.value.extra["options"]
    assert [option["name"] for option in options] == ["Springfield, MO", "Springfield, IL"]


def test_an_option_of_an_ambiguous_place_can_be_used_as_input():
    with pytest.raises(PlaceError) as error:
        resolve("Midway, GA", "start")
    assert "Add the state if it is missing" in str(error.value)
    options = error.value.extra["options"]
    assert [option["county"] for option in options] == ["Baker", "Hall"]
    assert resolve(options[1]["coordinates"], "start").lat == 34.0
