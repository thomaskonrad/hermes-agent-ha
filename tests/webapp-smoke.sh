#!/bin/sh
# Native Linux Docker host: the bridge gateway represents the Supervisor.
set -eu
image=${1:?image required}
volume=$(docker volume create)
network=$(docker network create --internal "hermes-smoke-$$")
cid=''
cleanup() {
    if [ -n "$cid" ]; then docker rm -f "$cid" >/dev/null; fi
    docker volume rm "$volume" >/dev/null
    docker network rm "$network" >/dev/null
}
trap cleanup EXIT

if docker run --rm "$image"; then
    echo "Missing settings should prevent startup" >&2
    exit 1
fi
docker run --rm -i -v "$volume:/opt/data" --entrypoint sh "$image" \
    -ec 'umask 077; cat > /opt/data/options.json' <<'JSON'
{"ha_url":"https://ha.example.invalid","owner_password":"FAKE-TEST-Owner-012345"}
JSON
cid=$(docker run -d --network "$network" -v "$volume:/opt/data" "$image")
timeout 120 docker wait "$cid" >/dev/null
docker logs "$cid" 2>&1 | grep -F 'FAIL-CLOSED: no valid Supervisor address'
docker rm "$cid" >/dev/null
cid=''

gateway=$(docker network inspect "$network" --format '{{(index .IPAM.Config 0).Gateway}}')
cid=$(docker run -d --network "$network" --add-host "supervisor:$gateway" -v "$volume:/opt/data" "$image")
ip=$(docker inspect "$cid" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
url="http://$ip:8099/api/auth/me"
status() {
    curl --noproxy '*' -s --max-time 3 -o /dev/null -w '%{http_code}' \
        -H "Host: $1" -H 'X-Ingress-Path: /api/hassio_ingress/disposable-test' "$url"
}
for _ in $(seq 1 90); do
    if [ "$(status ha.example.invalid || true)" = 401 ]; then break; fi
    sleep 2
done
test "$(status ha.example.invalid)" = 401
test "$(status other.example.invalid)" = 403
docker exec "$cid" sh -ec 'curl -q -fsS http://127.0.0.1:9120/api/health | grep -Eq "\"auth_required\":[[:space:]]*true"; ! curl -q -fsS http://127.0.0.1:9119/api/status'
