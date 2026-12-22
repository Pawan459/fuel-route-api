from typing import Any

import orjson
from rest_framework.renderers import BaseRenderer


class JSONRenderer(BaseRenderer):
    """Django REST Framework's own renderer needs 20 times as long for a route of 3,000 points."""

    media_type = "application/json"
    format = "json"
    charset = None

    def render(self, data: Any, accepted_media_type: Any = None, renderer_context: Any = None):
        return orjson.dumps(data, option=orjson.OPT_SERIALIZE_NUMPY)
