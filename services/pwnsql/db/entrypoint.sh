#!/bin/sh
set -eu
[ "$1" = postgres ] || exec "$@"

umask 077
if [ ! -s /pki/ca.crt ]; then
    printf '%s' "${APP_PASSWORD:-$(openssl rand -hex 24)}" > /pki/app.password
    openssl rand -hex 32 > /pki/session.key
    openssl req -x509 -newkey rsa:3072 -noenc -days 3650 -subj '/CN=PG Commons CA' \
        -addext 'basicConstraints=critical,CA:TRUE' -keyout /pki/ca.key -out /pki/ca.crt
    mkdir /pki/ca.db && touch /pki/ca.db/index.txt && echo 1000 > /pki/ca.db/crlnumber
    printf '[ca]\ndefault_ca=CA\n[CA]\ndatabase=/pki/ca.db/index.txt\ncrlnumber=/pki/ca.db/crlnumber\ndefault_md=sha256\ndefault_crl_days=3650\n' > /pki/ca.db/ca.cnf
    openssl ca -config /pki/ca.db/ca.cnf -keyfile /pki/ca.key -cert /pki/ca.crt -gencrl -out /pki/ca.crl
fi

if [ ! -s /pki/server.crt ]; then
    openssl req -newkey rsa:2048 -noenc -days 825 -subj '/CN=psql.k67s.cloud' \
        -CA /pki/ca.crt -CAkey /pki/ca.key -addext 'basicConstraints=CA:FALSE' \
        -addext 'subjectAltName=DNS:psql.k67s.cloud,DNS:localhost' -addext 'extendedKeyUsage=serverAuth' \
        -keyout /pki/server.key -out /pki/server.crt
fi
chown -R postgres:postgres /pki

export POSTGRES_PASSWORD=${POSTGRES_PASSWORD:-$(openssl rand -hex 24)}
export READER_PASSWORD=${READER_PASSWORD:-$(openssl rand -hex 24)}
export APP_PASSWORD=$(cat /pki/app.password)
exec docker-entrypoint.sh "$@" -c ssl=on -c ssl_ca_file=/pki/ca.crt \
    -c ssl_cert_file=/pki/server.crt -c ssl_key_file=/pki/server.key \
    -c ssl_crl_file=/pki/ca.crl \
    -c unix_socket_directories="/var/run/postgresql,$PGDATA"
