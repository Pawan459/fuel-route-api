"""The layer around Django that answers a repeated question from memory."""

import gzip
import json

import pytest
from django.core.wsgi import get_wsgi_application
from django.test import RequestFactory

from config import reply_memory


@pytest.fixture
def ask(places, stations, osrm):
    """Send a question through the memory. Returns status, headers and body."""
    app = reply_memory.ReplyMemory(get_wsgi_application())

    def send(encoding="gzip", **params):
        params = {"start": "Westtown, CO", "finish": "Easttown, KS", **params}
        request = RequestFactory().get(
            "/api/route/", params, headers={"accept-encoding": encoding, "host": "localhost"}
        )
        started = []
        body = b"".join(app(request.environ, lambda *args: started.extend(args)))
        return started[0], dict(started[1]), body

    send.app = app
    return send


def test_a_repeated_question_does_not_reach_django(ask, monkeypatch):
    first, second = ask(), ask()
    monkeypatch.setattr(ask.app, "app", None)  # calling Django now would fail
    third = ask()
    # The first reply is not kept, so that a repeated one never claims a routing call.
    calls = [json.loads(gzip.decompress(r[2]))["meta"]["routing_calls"] for r in (first, second)]
    assert calls == [1, 0]
    assert third[2] == second[2]
    assert third[1] == {**second[1], "Age": "0"}
    assert "Age" not in second[1]
    assert int(third[1]["Content-Length"]) == len(third[2])


def test_every_question_gets_its_own_reply(ask):
    for _ in range(3):
        packed, plain, other = ask(), ask(encoding="identity"), ask(start_gallons=20)
    assert packed[1]["Content-Encoding"] == "gzip"
    assert "Content-Encoding" not in plain[1]
    assert json.loads(gzip.decompress(packed[2])).keys() == json.loads(plain[2]).keys()
    assert json.loads(gzip.decompress(other[2]))["fuel"]["start_gallons"] == 20
    assert len(ask.app.replies) == 3


def test_errors_are_not_kept(ask):
    for _ in range(3):
        status, headers, _ = ask(finish="Springfield")
        assert status.startswith("400") and "Cache-Control" not in headers
    assert ask.app.replies == {}


def test_a_reply_is_dropped_after_an_hour(ask, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(reply_memory.time, "monotonic", lambda: now)
    ask(), ask()
    now += reply_memory.SECONDS - 1
    assert ask()[1]["Age"] == str(reply_memory.SECONDS - 1)
    now += 1
    assert "Age" not in ask()[1]
    assert ask()[1]["Age"] == "0"


def test_the_memory_has_a_limit(ask, monkeypatch):
    monkeypatch.setattr(reply_memory, "MAX_REPLIES", 5)
    for gallons in range(10, 40):
        ask(start_gallons=gallons)
        assert len(ask.app.replies) <= 5
