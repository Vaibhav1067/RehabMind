#!/bin/sh
# Entry point of the single-container backend (see Dockerfile).
# Secret to set on the host: GROQ_API_KEY.
# Variable to set: FRONTEND_ORIGINS, e.g. ["https://rehabmind.vercel.app"].
# For accounts with sign-in instead of the open demo, set OPEN_DEMO=false and, for an
# external Postgres, POSTGRES_HOST, POSTGRES_APP_PASSWORD and POSTGRES_MIGRATOR_PASSWORD.
set -eu

token() { python -c "import secrets; print(secrets.token_urlsafe(32))"; }

# Redis listens on 127.0.0.1 only and holds nothing that must survive a restart (sessions,
# rate limits, the job queue), so its password is made fresh on every boot. The same goes
# for the audio key: recordings wait on local disk for seconds and die with the container.
export APP_ENV=production
export OPEN_DEMO="${OPEN_DEMO:-true}"
if [ "$OPEN_DEMO" = "true" ]; then
  # Every visitor's data is made up and theirs alone, so it lives in a database inside this
  # container and goes when it does. Any external database settings are ignored: the demo
  # then depends on no other service's quota, and never touches a database with accounts.
  export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=5432 POSTGRES_SSL=false POSTGRES_DB=rehabmind
  export POSTGRES_APP_PASSWORD="$(token)" POSTGRES_MIGRATOR_PASSWORD="$(token)"
  # Nothing private to protect by signing visitors out early.
  export SESSION_IDLE_TIMEOUT_SECONDS=43200
  sh demo-db.sh start
else
  export POSTGRES_PORT="${POSTGRES_PORT:-5432}" POSTGRES_SSL=true
fi
export REDIS_URL=redis://127.0.0.1:6379/0 REDIS_PASSWORD="$(token)"
export AUDIO_STORE=file AUDIO_FILE_DIR=/home/app/audio
export AUDIO_ENCRYPTION_KEY="$(python -c 'import base64, secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())')"
# Required by the settings model; unused with the file audio store.
export S3_ACCESS_KEY=unused S3_SECRET_KEY="$(token)"
# Without a Groq key the site still runs: AI is off (rule-based practice) and spoken
# answers fail to transcribe, which the app already treats as "try again or type".
if [ -z "${GROQ_API_KEY:-}" ]; then
  echo "GROQ_API_KEY is not set: AI off, speech recognition unavailable" >&2
  export AI_PROVIDER=none GROQ_API_KEY=not-configured
fi
export AI_PROVIDER="${AI_PROVIDER:-groq}" SPEECH_PROVIDER="${SPEECH_PROVIDER:-groq}"
export AI_FAKE_FAULT_RATE=0

redis-server --bind 127.0.0.1 --requirepass "$REDIS_PASSWORD" \
  --dir /home/app/redis --save "" --appendonly no &

alembic upgrade head
python -m app.scripts.sync_stimuli

# Speech worker: restart it if it ever exits, without taking the API down.
(while true; do python -m app.workers.main || true; sleep 5; done) &

# Free instances sleep after 15 minutes without inbound traffic and take about a minute to
# wake. A request to our own public address every 5 minutes counts as traffic and keeps
# the instance awake. It hits the liveness endpoint only (no database, no AI).
if [ -n "${RENDER_EXTERNAL_URL:-}" ] && [ "${KEEP_AWAKE:-1}" = "1" ]; then
  (while true; do
    sleep 300
    python -c "import os, urllib.request; urllib.request.urlopen(os.environ['RENDER_EXTERNAL_URL'] + '/api/health/live', timeout=30)" >/dev/null 2>&1 || true
  done) &
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --no-server-header \
  --proxy-headers --forwarded-allow-ips '*'
