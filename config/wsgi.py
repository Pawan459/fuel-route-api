import os
from contextlib import suppress
from importlib import import_module

from django.conf import settings
from django.core.wsgi import get_wsgi_application
from django.db import DatabaseError

from .reply_memory import ReplyMemory

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = ReplyMemory(get_wsgi_application())


def warm_up() -> None:
    """Load the code, the outline of the USA and the stations now, not during the first request."""
    import_module(settings.ROOT_URLCONF)
    from trips.errors import NoStationsError
    from trips.geo import in_usa
    from trips.planner import all_stations

    in_usa(39, -98)
    with suppress(DatabaseError, NoStationsError):  # before `migrate` or `load_data`
        all_stations()


warm_up()
