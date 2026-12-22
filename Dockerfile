FROM python:3.15-slim
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
RUN useradd --create-home app && mkdir /app && chown app /app
USER app
WORKDIR /app
ENV UV_LINK_MODE=copy PYTHONUNBUFFERED=1 DJANGO_DEBUG=0

COPY --chown=app pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev

COPY --chown=app . .
# The data never changes at run time, so the database is built into the image.
RUN export DJANGO_SECRET_KEY=build \
 && .venv/bin/python manage.py migrate \
 && .venv/bin/python manage.py load_data

EXPOSE 8000
CMD [".venv/bin/gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4"]
