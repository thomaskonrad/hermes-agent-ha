#!/bin/sh
# Native Linux Docker host: the bridge gateway represents the Supervisor.
set -eu
image=${1:?image required}
volume=$(docker volume create)
network=$(docker network create --internal "hermes-smoke-$$")
cid=''
tls=$(mktemp -d)
cleanup() {
    rm -rf "$tls"
    if [ -n "$cid" ]; then docker rm -f "$cid" >/dev/null; fi
    docker volume rm "$volume" >/dev/null
    docker network rm "$network" >/dev/null
}
trap cleanup EXIT

if docker run --rm "$image"; then
    echo "Missing Supervisor options file should prevent startup" >&2
    exit 1
fi
docker run --rm -i -v "$volume:/opt/data" --entrypoint sh "$image" \
    -ec 'umask 077; cat > /opt/data/options.json' <<'JSON'
{}
JSON
cid=$(docker run -d --network "$network" -v "$volume:/opt/data" "$image")
timeout 120 docker wait "$cid" >/dev/null
docker logs "$cid" 2>&1 | grep -F 'FAIL-CLOSED: no valid Supervisor address'
docker rm "$cid" >/dev/null
cid=''

gateway=$(docker network inspect "$network" --format '{{(index .IPAM.Config 0).Gateway}}')
# A stale launch value takes precedence over dotenv files in Hermes. The
# gateway must still agree with ingress on the newly provisioned credential.
cid=$(docker run -d --network "$network" --add-host "supervisor:$gateway" \
    -e HERMES_DASHBOARD_SESSION_TOKEN=FAKE-TEST-stale-launch-value \
    -v "$volume:/opt/data" "$image")
ip=$(docker inspect "$cid" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
url="http://$ip:8099"
status() {
    curl -q --noproxy '*' -s --max-time 5 -o /dev/null -w '%{http_code}' \
        -H "Host: $1" -H "X-Forwarded-Proto: $2" -H "X-Remote-User-Groups: $3" \
        -H 'X-Ingress-Path: /api/hassio_ingress/disposable-test' "$url/api/auth/me"
}
for _ in $(seq 1 90); do
    if [ "$(status ha.example.invalid https system-admin || true)" = 200 ]; then break; fi
    if [ "$(docker inspect -f '{{.State.Running}}' "$cid")" != true ]; then
        echo "App exited before the gateway was ready" >&2
        exit 1
    fi
    sleep 2
done
test "$(status ha.example.invalid https system-admin)" = 200
test "$(status homeassistant.local:8123 http system-admin)" = 200
test "$(status 192.168.1.5:8123 http system-admin)" = 200
test "$(status ha.example.invalid https system-users)" = 403
test "$(status ha.example.invalid https '')" = 403
# Verify the sidebar style reaches the real gateway entry page.
curl -q --noproxy '*' -fsS --max-time 5 -H 'Host: ha.example.invalid' \
    -H 'X-Forwarded-Proto: https' -H 'X-Remote-User-Groups: system-admin' \
    -H 'X-Ingress-Path: /api/hassio_ingress/disposable-test' "$url/" |
    grep -Fq 'html[data-portal-safe-area] #root:not([data-browser-viewport])'
ticket() {
    curl -q --noproxy '*' -s --max-time 5 -o /dev/null -w '%{http_code}' -X POST \
        -H 'Host: homeassistant.local:8123' -H 'X-Forwarded-Proto: http' \
        -H 'X-Remote-User-Groups: system-admin' -H "Origin: $1" \
        -H 'X-Ingress-Path: /api/hassio_ingress/disposable-test' "$url/api/webapp/socket-ticket?socket=gateway"
}
test "$(ticket http://homeassistant.local:8123)" = 200
test "$(ticket http://other.local:8123)" = 403
test "$(ticket '')" = 403
docker exec "$cid" sh -ec '
    test "$(curl -q -s -o /dev/null -w "%{http_code}" http://127.0.0.1:9120/api/auth/me)" = 401
    test "$(curl -q -s -o /dev/null -w "%{http_code}" -H "Host: homeassistant.local:8123" \
        -H "X-Forwarded-Proto: http" -H "X-Remote-User-Groups: system-admin" \
        -H "X-Ingress-Path: /api/hassio_ingress/disposable-test" http://127.0.0.1:8099/)" = 403
    curl -q -fsS http://127.0.0.1:9120/api/health | grep -Eq "\"auth_required\":[[:space:]]*true"
    ! curl -q -fsS http://127.0.0.1:9119/api/status
'
# No mobile listener on a default boot, even inside the bridge.
if curl -q --noproxy '*' -ks --max-time 5 "https://$ip:9121/api/status" >/dev/null; then exit 1; fi

docker rm -f "$cid" >/dev/null
cid=''
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=mobile.test \
    -addext subjectAltName=DNS:mobile.test -keyout "$tls/privkey.pem" -out "$tls/fullchain.pem" 2>/dev/null
printf '%s\n' '{"mobile_enabled":true,"mobile_token":"FAKE-TEST-0123456789abcdef0123456789abcdef0123456789abcdef"}' > "$tls/options.json"
docker run --rm -i -v "$volume:/opt/data" --entrypoint sh "$image" \
    -ec 'umask 077; rm -f /opt/data/options.json; cat > /opt/data/options.json' < "$tls/options.json"
cid=$(docker run -d --network "$network" --add-host "supervisor:$gateway" \
    -v "$tls:/config:ro" -v "$volume:/opt/data" "$image")
ip=$(docker inspect "$cid" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
url="http://$ip:8099"
for _ in $(seq 1 90); do
    if [ "$(status ha.example.invalid https system-admin || true)" = 200 ]; then break; fi
    sleep 2
done
test "$(status ha.example.invalid https system-admin)" = 200
test "$(status ha.example.invalid https system-users)" = 403
docker run --rm -i --network "$network" --add-host "mobile.test:$ip" \
    -v "$tls/fullchain.pem:/fullchain.pem:ro" -v "$PWD/tests/mobile_client.py:/probe.py:ro" \
    --entrypoint /opt/hermes/.venv/bin/python "$image" /probe.py < "$tls/options.json"
if docker logs "$cid" 2>&1 | grep -F 'FAKE-TEST-0123456789' >/dev/null; then
    echo 'Mobile credential in container logs' >&2
    exit 1
fi
