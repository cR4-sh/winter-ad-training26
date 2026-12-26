# syntax=docker/dockerfile:1

FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libsqlite3-0 \
        socat \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY merrywishes /app/merrywishes
COPY cleaner.sh /usr/local/bin/cleaner.sh
RUN chmod +x /app/merrywishes /usr/local/bin/cleaner.sh \
    && mkdir -p /app/data

EXPOSE 1337

CMD ["socat", "TCP-LISTEN:1337,reuseaddr,fork", "EXEC:/app/merrywishes"]
