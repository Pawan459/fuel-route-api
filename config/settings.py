"""Django settings. Everything that changes between machines comes from the environment."""

import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key

# NumPy's matrix library starts one thread per core of the machine, even in a container that may use
# only a few of them. The threads then wait for each other: 110 ms instead of 7 for one route.
# This has to be set before NumPy is imported.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

DEBUG = os.environ.get("DJANGO_DEBUG") == "1"  # off by default: its error pages show too much
SECRET_KEY = get_random_secret_key()  # nothing is signed with it, so every start may use a new one
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
if render_host := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):  # set by the host of the live site
    ALLOWED_HOSTS.append(render_host)
# The address that visitors use, when a proxy in front has another one than the app.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
DEMO_UNTIL = os.environ.get("DEMO_UNTIL", "")  # the page says so, for example "June 2027"

INSTALLED_APPS = ["rest_framework", "trips"]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.QuickGzipMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Django's default ("same-origin") hides the Referer header, and the OpenStreetMap
# tile servers refuse requests without one.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("DATABASE_PATH", BASE_DIR / "db.sqlite3"),
        "CONN_MAX_AGE": None,  # keep the connection open between requests
    }
}

# Saved routes: in Redis if there is one, so that several servers share them, otherwise on disk.
# Both survive a restart. Each server also keeps the last ones in memory: see trips/routing.py.
REDIS_URL = os.environ.get("REDIS_URL")
ROUTE_CACHE = (
    {
        "BACKEND": "config.cache.SpareRedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {"socket_connect_timeout": 0.2, "socket_timeout": 0.5},
    }
    if REDIS_URL
    else {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": BASE_DIR / ".cache",
        "OPTIONS": {"MAX_ENTRIES": 1000},
    }
)
CACHES = {
    "default": {**ROUTE_CACHE, "TIMEOUT": 7 * 24 * 60 * 60},
}

# How long a finished answer may be kept: by the browser, and by nginx or a CDN in front of the app.
REPLY_SECONDS = 60 * 60
SHARED_REPLY_SECONDS = 7 * 24 * 60 * 60  # as long as a route is saved

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "URL_FORMAT_OVERRIDE": None,  # there is only JSON, so ?format= means nothing
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "trips.errors.exception_handler",
}

TIME_ZONE = "UTC"

# Without this, Django prints no errors unless DEBUG is on.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"django.request": {"handlers": ["console"], "propagate": False}},
}

# --- Trip planning ---------------------------------------------------------

VEHICLE_RANGE_MILES = 500
MILES_PER_GALLON = 10
TANK_GALLONS = VEHICLE_RANGE_MILES / MILES_PER_GALLON

# How far a station's city may be from the route. See README, "Which stations are on the route".
CORRIDOR_MILES = 5

# When a name fits several places, the largest is used if it has this many times the people of the
# next one. Otherwise the caller has to choose. See README, "Names that fit several places".
DOMINANT_RATIO = 10

# A stop must save at least this many dollars to be worth making. 0 gives the strict price minimum.
# See README, "Why stop_cost is 5".
DEFAULT_STOP_COST = 5

# Any server that speaks the OSRM HTTP API works here.
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")
OSRM_TIMEOUT_SECONDS = 10
OSRM_USER_AGENT = "fuel-route-api/0.1"
