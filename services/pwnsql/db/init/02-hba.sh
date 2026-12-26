#!/bin/sh
set -eu
cp /etc/pgcommons/pg_hba.conf /etc/pgcommons/pg_ident.conf "$PGDATA/"
