#!/bin/sh
export PGHOST="$PGDATA"
while true; do
    until pg_isready -q -d control; do sleep 1; done
    psql -XAt -d postgres -c "SELECT datname FROM pg_database WHERE datname ~ '^t_[0-9a-f]{12}$'" | while read -r database; do
        psql -Xq -d "$database" -f /etc/pgcommons/clean.sql
    done
    sleep 60
done
