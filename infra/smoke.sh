#!/bin/sh
# Post-deploy smoke test (SRS 13.3 step 8): health, readiness and a guest session.
# Usage: infra/smoke.sh https://api.example.duckdns.org
set -eu
base="${1:?usage: smoke.sh BASE_URL}"
fail() { echo "SMOKE FAIL: $*" >&2; exit 1; }
for i in $(seq 1 30); do
  curl -fsS "$base/healthz" >/dev/null 2>&1 && break
  sleep 10
done
curl -fsS "$base/healthz" | grep -q '"ok"' || fail "healthz"
curl -fsS "$base/readyz" | grep -q '"ok"' || fail "readyz"
token=$(curl -fsS -X POST "$base/v1/sessions" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')
[ -n "$token" ] || fail "no guest token"
curl -fsS -H "Authorization: Bearer $token" "$base/v1/me" | grep -q '"guest"' || fail "/v1/me"
curl -fsS -H "Authorization: Bearer $token" "$base/v1/aims" | grep -q '"aims"' || fail "/v1/aims"
echo "smoke ok: $base"
