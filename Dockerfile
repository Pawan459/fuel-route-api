FROM ghcr.io/astral-sh/uv:python3.15-trixie-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY manage.py ./
COPY config config
COPY trips trips
COPY data data
# The places and stations never change while the app runs, so they are loaded into the image.
RUN .venv/bin/python manage.py migrate -v 0 && .venv/bin/python manage.py load_data \
    && .venv/bin/python -m compileall -q config trips && chmod -R a+rX /app

FROM python:3.15-slim-trixie
COPY --from=build /app /app
WORKDIR /app
# For the saved routes when there is no Redis.
RUN mkdir -p .cache && chown nobody .cache
USER nobody
EXPOSE 8000
# One process, so that all requests share the routes in its memory. Granian passes a request to
# Python in about half the time that gunicorn's threads take.
CMD [".venv/bin/granian", "config.wsgi:application", "--interface", "wsgi", "--host", "0.0.0.0", \
     "--port", "8000", "--blocking-threads", "8", "--no-ws"]
