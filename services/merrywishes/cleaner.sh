#!/bin/sh
set -eu

while true; do
    sleep 900
    rm -f \
        /data/users.db /data/users.db-wal /data/users.db-shm /data/users.db-journal \
        /data/wishes.db /data/wishes.db-wal /data/wishes.db-shm /data/wishes.db-journal
done
