import numpy as np
import pytest

from tests.conftest import encode_polyline
from trips import geo


def test_decodes_the_example_from_the_polyline_specification():
    points = geo.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert points.tolist() == [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]]


def test_decoder_reverses_the_encoder():
    points = np.random.default_rng(1).uniform((25, -125), (49, -67), (500, 2)).round(5)
    assert np.allclose(geo.decode_polyline(encode_polyline(points)), points, atol=1e-9)


def test_miles_along_a_meridian():
    # One degree of latitude is 69.1 miles on this sphere.
    assert geo.miles_along(np.array([(40.0, -100), (41, -100), (43, -100)])) == pytest.approx(
        [0, 69.09, 207.28], abs=0.01
    )


def test_coarse_pass_loses_no_station():
    rng = np.random.default_rng(2)
    for _ in range(30):
        turns = np.array([39, -98]) + np.cumsum(rng.uniform(-1.5, 1.5, (12, 2)), axis=0)
        line, miles = geo.resample(turns, 0.5)
        points = rng.uniform(turns.min(axis=0) - 1, turns.max(axis=0) + 1, (3000, 2))
        points, line = geo.unit_vectors(points), geo.unit_vectors(line)
        rows, index, distance = geo.within(points, line, miles[1], 5)
        full_index, full_distance = geo.nearest(points, line)
        assert rows.tolist() == np.flatnonzero(full_distance <= 5).tolist()
        assert index.tolist() == full_index[rows].tolist()
        assert np.allclose(distance, full_distance[rows])


def test_simplify_stays_within_the_tolerance():
    x = np.linspace(0, 6, 3000)
    curve = np.column_stack((39 + np.sin(x) / 5, -100 + x))
    short = geo.simplify(curve, 0.5)
    assert len(short) < 100
    drawn, _ = geo.resample(short, 0.02)
    assert geo.nearest(geo.unit_vectors(curve), geo.unit_vectors(drawn))[1].max() < 0.52
    assert short[0].tolist() == curve[0].tolist() and short[-1].tolist() == curve[-1].tolist()


def simplify_one_by_one(points, tolerance):
    """The textbook version: one piece of the line at a time."""
    flat = points * [69, 69 * np.cos(np.radians(points[:, 0].mean()))]
    keep, todo = {0, len(points) - 1}, [(0, len(points) - 1)]
    while todo:
        first, last = todo.pop()
        chord = flat[last] - flat[first]
        offsets = flat[first + 1 : last] - flat[first]
        if length := np.hypot(*chord):
            distances = abs(offsets[:, 0] * chord[1] - offsets[:, 1] * chord[0]) / length
        else:
            distances = np.hypot(*offsets.T)
        if len(distances) and distances.max() > tolerance:
            middle = first + 1 + int(distances.argmax())
            keep.add(middle)
            todo += [(first, middle), (middle, last)]
    return points[sorted(keep)]


def test_simplify_gives_the_textbook_result():
    rng = np.random.default_rng(3)
    for size in [2, 3, 4, 10, 100, 1000, 5000]:
        line = np.array([39, -98]) + np.cumsum(rng.normal(0, 0.01, (size, 2)), axis=0)
        round_trip = np.vstack((line, line[::-1]))  # it ends where it starts
        for points in (line, round_trip):
            expected = simplify_one_by_one(points, 0.5)
            assert geo.simplify(points, 0.5).tolist() == expected.tolist()


@pytest.mark.parametrize(
    ("lat", "lon", "inside"),
    [
        (32.78, -96.80, True),  # Dallas
        (42.33, -83.05, True),  # Detroit
        (42.30, -83.02, False),  # Windsor, Ontario, on the other side of the river
        (32.72, -117.16, True),  # San Diego
        (32.51, -117.02, False),  # Tijuana
        (24.56, -81.78, True),  # Key West
        (61.22, -149.90, True),  # Anchorage
        (21.31, -157.86, True),  # Honolulu
        (51.51, -0.13, False),  # London
        (30.0, -70.0, False),  # the Atlantic
        (0.0, 0.0, False),
    ],
)
def test_in_usa(lat, lon, inside):
    assert geo.in_usa(lat, lon) is inside
