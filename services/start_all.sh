#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

for dir in */; do
    if [[ -f "$dir/docker-compose.yml" || -f "$dir/compose.yml" ||
          -f "$dir/docker-compose.yaml" || -f "$dir/compose.yaml" ]]; then
        echo "Starting ${dir%/}"
        (cd -- "$dir" && docker compose up -d --build)
    fi
done
