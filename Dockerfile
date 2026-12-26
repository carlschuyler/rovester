# Stage 1: Python dependencies from uv.lock
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/local/bin/python3

# Stage 2: runtime
FROM python:3.13-slim
WORKDIR /app
# The deploy time and commit (YYYY-MM-DD_hh.mm.ss_<short sha>, UTC); see `docker inspect`
ARG ROVESTER_VERSION=dev
ENV ROVESTER_VERSION=${ROVESTER_VERSION}
RUN useradd --create-home --shell /bin/sh appuser
COPY --from=builder /app/.venv .venv
COPY *.py ./
COPY migrations migrations
COPY geo/cities.tsv.gz geo/
COPY static static
COPY demo demo
# Readable whatever the checkout's permissions; /app writable for the SQLite fallback when
# DATABASE_URL isn't set (the smoke test uses it)
RUN chmod -R a+rX /app && chown appuser /app
ENV PATH=/app/.venv/bin:$PATH HOST=0.0.0.0 PORT=8000
USER appuser
EXPOSE 8000
CMD ["python", "app.py", "serve"]
