import gzip
import io
import json
import logging

import httpx
import pytest

from config import settings as shipped
from trips import routing
from trips.models import FuelStation

pytestmark = pytest.mark.usefixtures("places")


def get(client, **params):
    return client.get("/api/route/", params)


@pytest.fixture
def upstream(monkeypatch):
    """Let the real client code run, but answer in place of the server."""

    def use(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(routing, "client", httpx.Client(transport=transport))

    return use


def test_plan_adds_up(client, stations, osrm):
    response = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=10)
    body = response.json()
    assert response.status_code == 200
    # 10 gallons reach mile 100. So station 1 ($3.60, mile 54) sells enough to get to station 2
    # ($3.00, mile 163). Station 4 is the cheapest in the file, but it is not on the route.
    first, second = stops = body["fuel_stops"]
    assert [stop["name"] for stop in stops] == ["Station 1", "Station 2"]
    assert (first["mile"], second["mile"]) == (
        pytest.approx(54.3, abs=0.4),
        pytest.approx(162.9, abs=0.4),
    )
    assert first["range_left_on_arrival"] == pytest.approx(100 - first["mile"], abs=0.2)
    assert second["range_left_on_arrival"] == 0
    assert second["miles_from_route"] == pytest.approx(1.4, abs=0.1)
    for stop in stops:
        assert stop["cost"] == round(stop["gallons"] * stop["price_per_gallon"], 2)
    fuel = body["fuel"]
    assert fuel["total_cost"] == pytest.approx(first["cost"] + second["cost"])
    assert fuel["gallons_bought"] == pytest.approx(fuel["gallons_burned"] - 10, abs=0.01)
    legs = [first["leg_miles"], second["leg_miles"], body["last_leg_miles"]]
    assert sum(legs) == pytest.approx(body["distance_miles"], abs=0.2)
    assert body["driving_hours"] == pytest.approx(body["distance_miles"] / 60, abs=0.1)


def test_a_stop_that_saves_too_little_is_left_out(client, stations, osrm):
    trip = {"start": "Westtown, CO", "finish": "Easttown, KS", "start_gallons": 10}
    cheapest = get(client, **trip, stop_cost=0).json()["fuel"]
    body = get(client, **trip, stop_cost=50).json()
    assert [stop["name"] for stop in body["fuel_stops"]] == ["Station 1"]
    assert body["fuel"]["total_cost"] > cheapest["total_cost"]
    assert body["fuel"]["lowest_possible"] == {"total_cost": cheapest["total_cost"], "stops": 2}


def test_a_reserve_is_never_burnt(client, stations, osrm):
    trip = {"start": "Westtown, CO", "finish": "Easttown, KS", "start_gallons": 20}
    plain = get(client, **trip, stop_cost=0).json()
    careful = get(client, **trip, stop_cost=0, reserve_miles=60).json()
    assert min(stop["range_left_on_arrival"] for stop in careful["fuel_stops"]) >= 60
    bought = careful["fuel"]["gallons_bought"] - plain["fuel"]["gallons_bought"]
    assert bought == pytest.approx(6, abs=0.01)  # it is still in the tank at the finish
    habit = plain["fuel"]["filling_up_when_nearly_empty"]
    assert habit["total_cost"] >= plain["fuel"]["total_cost"]


def test_map_is_geojson_with_route_ends_and_stops(client, stations, osrm):
    body = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=20).json()
    features = body["map"]["features"]
    kinds = [feature["properties"]["kind"] for feature in features]
    assert kinds == ["route", "start", "finish", "fuel_stop"]
    assert features[0]["geometry"]["coordinates"][0] == [-104.0, 39.0]  # longitude first
    prices = features[0]["properties"]["station_prices"]
    assert [price for _, price in prices] == [3.6, 3.0, 3.25]
    assert prices[0][0] == pytest.approx(54.3, abs=0.4)
    assert "start_gallons=20" in body["map_url"]
    page = client.get(body["map_url"])
    assert page.status_code == 200
    # OpenStreetMap refuses tile requests that carry no Referer.
    assert page.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_map_url_behind_a_proxy(client, stations, osrm, settings):
    settings.PUBLIC_URL = "https://example.org"
    body = get(client, start="Westtown, CO", finish="Easttown, KS").json()
    assert body["map_url"].startswith("https://example.org/?start=Westtown")


def test_one_routing_call_then_none(client, stations, osrm):
    first = get(client, start="Westtown, CO", finish="Easttown, KS").json()
    second = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=20).json()
    assert len(osrm) == 1
    assert [first["meta"]["routing_calls"], second["meta"]["routing_calls"]] == [1, 0]
    get(client, start="Westtown, CO", finish="Neartown, KS")
    assert len(osrm) == 2


def test_a_new_corridor_matches_the_stations_again(client, stations, osrm, settings):
    def considered():
        body = get(client, start="Westtown, CO", finish="Easttown, KS").json()
        return body["meta"]["stations_considered"]

    assert considered() == 3
    settings.CORRIDOR_MILES = 1  # station 2 is 1.4 miles off the road
    assert considered() == 2


def test_what_may_be_kept(client, stations, osrm):
    def ask(**params):
        return get(client, **{"start": "Westtown, CO", "finish": "Easttown, KS", **params})

    assert "Cache-Control" not in ask()  # it says that it made a routing call
    assert ask()["Cache-Control"] == "public, max-age=3600, s-maxage=604800"
    assert "Cache-Control" not in ask(finish="Springfield")  # an error


def test_compressed_and_plain_replies_say_the_same(client, stations, osrm):
    def ask(encoding):
        trip = {"start": "Westtown, CO", "finish": "Easttown, KS", "start_gallons": 10}
        response = client.get("/api/route/", trip, headers={"accept-encoding": encoding})
        assert int(response["Content-Length"]) == len(response.content)
        return response

    ask("gzip")  # the only one with a routing call
    body = json.loads(gzip.decompress(ask("gzip").content))
    plain = ask("identity").json()
    assert "Content-Encoding" not in ask("identity")
    for answer in (body, plain):
        answer["meta"].pop("compute_ms")
    assert body == plain
    assert len(body["map"]["features"][0]["geometry"]["coordinates"]) >= 2


def test_saved_routes_are_forgotten_oldest_first(client, stations, osrm, monkeypatch):
    monkeypatch.setattr(routing, "MEMORY_ROUTES", 2)
    for finish in ("Easttown, KS", "Neartown, KS", "Easttown, KS", "Boston, MA"):
        get(client, start="Westtown, CO", finish=finish)
    assert len(routing.memory) == 2
    assert not any("-97.0" in key for key in routing.memory)  # Neartown was used longest ago
    get(client, start="Westtown, CO", finish="Neartown, KS")
    assert len(osrm) == 3  # it was still in the cache behind the memory


def test_an_answer_does_not_need_redis(client, stations, osrm, settings):
    settings.CACHES = {
        **settings.CACHES,
        "default": {
            "BACKEND": "config.cache.SpareRedisCache",
            "LOCATION": "redis://127.0.0.1:1",  # nothing listens there
        },
    }
    for _ in range(2):
        response = get(client, start="Westtown, CO", finish="Easttown, KS")
        assert response.status_code == 200
    assert len(osrm) == 1


def test_calls_to_the_routing_server_take_turns(monkeypatch):
    waits = []
    monkeypatch.setattr(routing.time, "sleep", waits.append)
    monkeypatch.setattr(routing.time, "monotonic", lambda: 100.0)
    for _ in range(6):
        routing.wait_for_turn()
    assert waits == [0, 1, 2, 3, 4, 5]
    with pytest.raises(routing.RoutingUnavailableError):
        routing.wait_for_turn()


def test_short_trip_buys_nothing(client, stations, osrm):
    body = get(client, start="Westtown, CO", finish="Easttown, KS").json()
    assert body["fuel_stops"] == []
    fuel = body["fuel"]
    assert fuel["total_cost"] == 0
    # The response explains the $0 and shows what the fuel burnt is worth.
    assert body["summary"].startswith("No fuel stop is needed: the trip burns 48.8 gallons")
    assert fuel["starting_fuel"]["price_assumed"] == 3.25  # the median of 3.00, 3.25 and 3.60
    assert fuel["starting_fuel"]["gallons_used"] == fuel["gallons_burned"]
    assert fuel["starting_fuel"]["worth"] == round(fuel["gallons_burned"] * 3.25, 2)
    assert fuel["total_cost_with_starting_fuel"] == fuel["starting_fuel"]["worth"]


def test_empty_tank_pays_for_every_gallon(client, stations, osrm):
    FuelStation.objects.create(
        opis_id=5, name="E", address="", city="", state="KS", price=3, lat=39, lon=-96.95
    )  # 3 miles ahead, which counts as being at the start
    body = get(client, start="Neartown, KS", finish="Easttown, KS", start_gallons=0).json()
    fuel = body["fuel"]
    assert fuel["gallons_bought"] == fuel["gallons_burned"]
    assert fuel["total_cost"] == fuel["total_cost_with_starting_fuel"] > 0
    assert "in the tank" not in body["summary"]


def test_starting_fuel_has_a_price_without_stations_on_the_route(client, stations, osrm):
    body = get(client, start="Boston, MA", finish="New York, NY").json()
    assert body["meta"]["stations_considered"] == 0
    assert body["fuel"]["starting_fuel"]["price_is_median_of"] == "all US stations"


def test_response_says_which_boston_was_used(client, stations, osrm):
    body = get(client, start="Boston", finish="New York, NY").json()
    assert body["start"]["label"] == "Boston, MA"
    assert "was used" in body["start"]["note"]
    assert body["start"]["alternatives"][0]["name"] == "Boston, GA"
    assert body["finish"]["note"] == ""


def test_two_points_on_the_same_spot(client, stations, osrm):
    body = get(client, start="39,-100", finish="39,-100.00001").json()
    assert body["distance_miles"] == 0
    assert body["fuel_stops"] == []


def test_fuel_gap_is_explained(client, stations, osrm):
    response = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=1)
    error = response.json()["error"]
    assert response.status_code == 422
    assert error["code"] == "fuel_gap"
    assert error["runs_dry_at_mile"] == 10
    assert error["gap_miles"] == [0, pytest.approx(54.3, abs=0.4)]
    assert "Needed to get there: 6 gal." in error["message"]
    assert error["needed_gallons"] == 6
    assert get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=6).json()["fuel"]


@pytest.mark.parametrize(
    ("params", "code", "field"),
    [
        ({"start": "Westtown, CO"}, "invalid_input", None),
        ({"start": "", "finish": "Easttown, KS"}, "invalid_input", None),
        (
            {"start": "Westtown, CO", "finish": "Easttown, KS", "start_gallons": 51},
            "invalid_input",
            None,
        ),
        (
            {"start": "Westtown, CO", "finish": "Easttown, KS", "stop_cost": "nan"},
            "invalid_input",
            None,
        ),
        ({"start": "Westtown, CO", "finish": "westtown, colorado"}, "same_place", None),
        ({"start": "Westtown, CO", "finish": "Springfield"}, "ambiguous_place", "finish"),
        ({"start": "Paris, France", "finish": "Easttown, KS"}, "outside_usa", "start"),
    ],
)
def test_bad_input_never_reaches_the_routing_server(client, stations, osrm, params, code, field):
    response = get(client, **params)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == code
    assert response.json()["error"].get("field") == field
    assert osrm == []


def test_every_error_has_the_same_shape(client):
    assert client.post("/api/route/").json()["error"]["code"] == "method_not_allowed"
    assert client.get("/api/route/?format=xml").json()["error"]["code"] == "invalid_input"


def test_a_crash_is_logged_but_not_shown(client, monkeypatch):
    assert not shipped.DEBUG  # its error page shows the settings and the code
    handler = logging.getLogger("django.request").handlers[0]
    monkeypatch.setattr(handler, "stream", io.StringIO())
    monkeypatch.setattr("trips.views.plan_trip", None)
    client.raise_request_exception = False
    response = get(client, start="Westtown, CO", finish="Easttown, KS")
    assert response.status_code == 500
    assert b"Traceback" not in response.content
    assert "Traceback" in handler.stream.getvalue()


def test_no_stations_loaded(client, osrm):
    # The places are loaded by the same command, so this may not say that the place is unknown.
    response = get(client, start="Nowhereville", finish="Easttown, KS")
    assert response.status_code == 503
    # Loading the data is enough; no restart is needed.
    FuelStation.objects.create(
        opis_id=1, name="A", address="", city="", state="KS", price=3, lat=39, lon=-100
    )
    response = get(client, start="Westtown, CO", finish="Easttown, KS")
    assert response.status_code == 200


def raise_timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


def raise_connection(request):
    raise httpx.ConnectError("down", request=request)


@pytest.mark.parametrize(
    ("handler", "status", "code"),
    [
        (raise_timeout, 502, "routing_timeout"),
        (raise_connection, 502, "routing_unavailable"),
        (lambda r: httpx.Response(200, text="<html>"), 502, "routing_unavailable"),
        (lambda r: httpx.Response(429, json={"message": "slow down"}), 502, "routing_unavailable"),
        (lambda r: httpx.Response(200, json=["?"]), 502, "routing_unavailable"),
        (lambda r: httpx.Response(200, json={"code": "Ok"}), 502, "routing_unavailable"),
        (lambda r: httpx.Response(400, json={"code": "NoRoute"}), 422, "no_route"),
        (
            lambda r: httpx.Response(
                200, json={"code": "Ok", "waypoints": [{"distance": 10}, {"distance": 90000}]}
            ),
            422,
            "no_route",
        ),
    ],
)
def test_routing_server_problems(client, stations, upstream, handler, status, code):
    upstream(handler)
    response = get(client, start="Westtown, CO", finish="Honolulu, HI")
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_request_to_osrm(client, stations, upstream):
    seen = []

    def handler(request):
        seen.append(request.url)
        return httpx.Response(400, json={"code": "NoRoute"})

    upstream(handler)
    get(client, start="Westtown, CO", finish="Easttown, KS")
    assert seen[0].path == "/route/v1/driving/-104.000000,39.000000;-95.000000,39.000000"
