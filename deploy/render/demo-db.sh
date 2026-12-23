#!/bin/sh
# The open demo's own Postgres, inside the container (see start.sh).
#   create - at image build: data directory, roles and database, same role split as elsewhere
#   start  - on boot: run it, with the role passwords from the environment
# Nothing in it outlives the container, so it runs without durability (no fsync).
set -eu

DIR=/home/app/pg
export PGHOST="$DIR" PGUSER=app PGDATABASE=postgres
SETTINGS="-c listen_addresses=127.0.0.1 -c unix_socket_directories=$DIR
  -c fsync=off -c synchronous_commit=off -c full_page_writes=off
  -c wal_level=minimal -c max_wal_senders=0 -c max_wal_size=128MB
  -c shared_buffers=32MB -c max_connections=30 -c jit=off"

up() { pg_ctl -D "$DIR/data" -l "$DIR/log" -o "$(echo $SETTINGS)" -w start >/dev/null; }

case "$1" in
  create)
    # The socket is for this container's own user; over TCP the roles need their passwords.
    initdb -D "$DIR/data" --auth-local=peer --auth-host=scram-sha-256 -E UTF8 --locale=C.UTF-8 >/dev/null
    up
    # Placeholder passwords: `start` replaces them before anything can connect.
    POSTGRES_USER=app POSTGRES_MIGRATOR_PASSWORD=unset POSTGRES_APP_PASSWORD=unset \
      DATABASES=rehabmind sh 01-roles-and-databases.sh
    pg_ctl -D "$DIR/data" -m fast -w stop >/dev/null
    ;;
  start)
    # Left by a killed container: its process id may now belong to something else.
    rm -f "$DIR/data/postmaster.pid"
    up
    psql -q -v ON_ERROR_STOP=1 -v m="$POSTGRES_MIGRATOR_PASSWORD" -v a="$POSTGRES_APP_PASSWORD" <<'SQL'
ALTER ROLE rehabmind_migrator PASSWORD :'m';
ALTER ROLE rehabmind_app PASSWORD :'a';
SQL
    ;;
esac
