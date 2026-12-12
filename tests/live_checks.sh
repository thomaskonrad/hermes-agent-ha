#!/bin/sh
set -eu
curl -fsS --max-time 5 http://127.0.0.1:9120/api/health | grep -Eq '"auth_required":[[:space:]]*true'
test "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8099/)" = 403
