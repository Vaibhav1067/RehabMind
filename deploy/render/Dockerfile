# RehabMind backend as ONE small container, for a free 512 MB instance (Render).
# Runs the API, the speech worker, Redis and, for the open demo, Postgres together. The
# language model and speech recognition are hosted (Groq), because neither fits in 512 MB.
# Build context: the repository root.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

RUN apt-get update \
    && apt-get install -y --no-install-recommends redis-server postgresql-15 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv==0.11.21
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/app ./app
COPY deploy/render/start.sh deploy/render/demo-db.sh ./
COPY docker/postgres/initdb/01-roles-and-databases.sh ./

RUN useradd --system --uid 10001 --create-home app \
    && mkdir -p /home/app/audio /home/app/redis /home/app/pg \
    && chown -R app:app /home/app
USER app
ENV PATH=/opt/venv/bin:/usr/lib/postgresql/15/bin:$PATH
# Created here, not on boot: a free instance has a tenth of a CPU.
RUN sh demo-db.sh create

EXPOSE 10000
CMD ["sh", "start.sh"]
