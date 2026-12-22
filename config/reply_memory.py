"""Answer a repeated question from memory, before Django starts to work on it."""

import time
from collections.abc import Callable, Iterable
from typing import Any

SECONDS = 60 * 60
KEEP = f"public, max-age={SECONDS}"  # a reply with this Cache-Control header is kept
MAX_REPLIES = 500  # at most 40 MB in every worker

# Everything in a request that can change the reply.
QUESTION = (
    "REQUEST_METHOD",
    "wsgi.url_scheme",
    "HTTP_HOST",
    "PATH_INFO",
    "QUERY_STRING",
    "HTTP_ACCEPT",
    "HTTP_ACCEPT_ENCODING",
)


class ReplyMemory:
    """A WSGI application around another one. It keeps finished replies, already compressed."""

    def __init__(self, app: Callable[..., Iterable[bytes]]):
        self.app = app
        self.replies: dict[tuple, tuple[str, list[tuple[str, str]], tuple[bytes], float]] = {}

    def __call__(self, environ: dict[str, Any], start_response: Callable) -> Iterable[bytes]:
        question = tuple(map(environ.get, QUESTION))
        if kept := self.replies.get(question):
            status, headers, body, kept_since = kept
            age = int(time.monotonic() - kept_since)
            if age < SECONDS:
                start_response(status, [*headers, ("Age", str(age))])
                return body

        started: list = []

        def note_and_start(status: str, headers: list[tuple[str, str]], *rest: Any) -> Any:
            started[:] = status, headers
            return start_response(status, [*headers], *rest)

        reply = self.app(environ, note_and_start)
        status, headers = started
        if ("Cache-Control", KEEP) not in headers:
            return reply
        body = (b"".join(reply),)
        reply.close()  # type: ignore[attr-defined]  # Django ends the request here
        if len(self.replies) >= MAX_REPLIES:
            self.replies.clear()
        self.replies[question] = status, headers, body, time.monotonic()
        return body
