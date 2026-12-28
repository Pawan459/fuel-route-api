"""Write an answer as JSON and compress it, without doing the same work twice.

Nearly all of an answer is the line of the road, which is the same for every question about it. So
the line is written and compressed once, and each answer is put together around it.
"""

import json
import zlib
from typing import Any

GZIP_HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x04\xff"
HOLE = b'"coordinates":null'  # quotes inside a JSON text are escaped, so no input can look like it


class Fragment:
    """A piece of JSON that is ready to be sent, plain or compressed."""

    def __init__(self, value: Any):
        self.plain = to_json(value)
        self.deflated = deflate(self.plain, level=9)


def to_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def deflate(data: bytes, level: int, last: bool = False) -> bytes:
    """One stretch of a deflate stream. It refers to nothing before it, so they can be joined."""
    packer = zlib.compressobj(level, zlib.DEFLATED, -zlib.MAX_WBITS)
    return packer.compress(data) + packer.flush(zlib.Z_FINISH if last else zlib.Z_FULL_FLUSH)


def render(answer: dict[str, Any], line: Fragment, gzip: bool) -> bytes:
    """The answer as JSON, with the line in the first place that has null for coordinates."""
    before, _, after = to_json(answer).partition(HOLE)
    before += HOLE.removesuffix(b"null")
    if not gzip:
        return before + line.plain + after
    checksum = zlib.crc32(after, zlib.crc32(line.plain, zlib.crc32(before)))
    size = len(before) + len(line.plain) + len(after)
    return b"".join(
        (
            GZIP_HEADER,
            deflate(before, level=1),
            line.deflated,
            deflate(after, level=1, last=True),
            checksum.to_bytes(4, "little"),
            size.to_bytes(4, "little"),
        )
    )
