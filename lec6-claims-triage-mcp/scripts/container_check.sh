#!/usr/bin/env bash
# SEC-22/SEC-23 container checks against the running Compose service (T-030, T-031, MT-22, MT-23).
set -uo pipefail
cd "$(dirname "$0")/.."
svc=claims-data-mcp
fail=0
check() { if eval "$2" >/dev/null 2>&1; then echo "PASS  $1"; else echo "FAIL  $1"; fail=1; fi; }
ex() { docker compose exec -T "$svc" "$@"; }

check "runs as non-root (uid 10001)"          '[[ "$(ex id -u)" == "10001" ]]'
check "root filesystem is read-only"           '! ex sh -c "touch /probe"'
check "no effective capabilities"              '[[ "$(ex sh -c "grep CapEff /proc/1/status" | awk "{print \$2}")" == "0000000000000000" ]]'
check "no package manager in the image"        '! ex sh -c "command -v apt-get || command -v dpkg"'
check "database file is 0600, owned by 10001"  '[[ "$(ex stat -c "%a %u" /data/claims.db)" == "600 10001" ]]'
check "core dumps disabled"                    '[[ "$(ex sh -c "ulimit -c")" == "0" ]]'
check "host port bound to 127.0.0.1 only"      'docker compose config | grep -q "host_ip: 127.0.0.1"'
check "/health answers without a token"        'curl -fsS http://127.0.0.1:8000/health | grep -q "\"status\":\"ok\""'
check "/mcp without a token is 401"            '[[ "$(curl -s -o /dev/null -w "%{http_code}" -X POST http://127.0.0.1:8000/mcp -H "Content-Type: application/json" -d "{}")" == "401" ]]'
check "foreign Origin is 403"                  '[[ "$(curl -s -o /dev/null -w "%{http_code}" -X POST http://127.0.0.1:8000/mcp -H "Origin: https://evil.example" -H "Authorization: Bearer $(uv run -q python scripts/mint_token.py caller intake)" -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" -d "{}")" == "403" ]]'
check "no signing key in container logs"       '! docker compose logs "$svc" | grep -qF "$(cat secrets/caller_jwt_key)"'
exit $fail
