#!/bin/sh
set -eu

psql --username "$POSTGRES_USER" --dbname postgres --no-password \
    -v ON_ERROR_STOP=1 -v app_password="$POSTGRES_PASSWORD" <<'SQL'
CREATE ROLE testmine LOGIN PASSWORD :'app_password';
GRANT pg_read_all_stats TO testmine;
CREATE DATABASE yeastmine_test OWNER testmine;
CREATE DATABASE yeastmine_test_profile OWNER testmine;
SQL
