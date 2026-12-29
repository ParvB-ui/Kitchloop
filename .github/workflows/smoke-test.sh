#!/usr/bin/env bash
# Use a freshly started Kitchloop the way a new household would.
set -euo pipefail
base="$1"

for _ in $(seq 60); do
  curl -fsS -m 2 "$base/api/health" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "$base/api/health"

curl -fsS "$base/" | grep -q '<div id="root">'
curl -fsS "$base/api/docs" >/dev/null

token=$(curl -fsS "$base/api/auth/register" -H 'Content-Type: application/json' \
  -d '{"name":"Smoke","email":"smoke@example.test","password":"a-throwaway-password"}' | jq -er .access_token)
auth="Authorization: Bearer $token"

curl -fsS "$base/api/inventory" -H "$auth" -H 'Content-Type: application/json' \
  -d '{"name":"Rice","category":"Pantry","subcategory":"Rice & grains","quantity":2,"unit":"kg"}' >/dev/null
curl -fsS "$base/api/inventory" -H "$auth" | jq -e '.items | length == 1' >/dev/null

# A phone photo is several megabytes, which nginx rejects unless its limit is raised.
photo=$(mktemp)
{ printf '\x89PNG\r\n\x1a\n'; head -c 5000000 /dev/zero; } >"$photo"
curl -fsS "$base/api/receipts/upload" -H "$auth" -F "file=@$photo;type=image/png" | jq -e '.status == "manual_review"' >/dev/null

# The demo account must stay unavailable in production.
test "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$base/api/demo/seed")" = 404
echo "Smoke test passed"
