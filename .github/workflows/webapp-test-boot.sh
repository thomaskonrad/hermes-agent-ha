#!/usr/bin/env bash
# Native Linux Docker runner. Only the mock Supervisor (the bridge gateway)
# may enter :8099. No port mappings, existing HA files, tokens or profiles.
set -euo pipefail
image=${1:?candidate image required}
net="webapp-ci-$$"; app="$net-app"; volume="$net-data"
work=$(mktemp -d)
umask 077
cleanup() {
  docker rm -fv "$app" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
docker network create --internal "$net" >/dev/null
docker volume create "$volume" >/dev/null
gateway=$(docker network inspect "$net" --format '{{(index .IPAM.Config 0).Gateway}}')
mount="type=volume,source=$volume,target=/opt/data"
origin=https://sidebar-fixture.invalid:18080
prefix=/api/hassio_ingress/disposable-test
python3 - "$origin" >"$work/options.json" <<'PY'
import json, secrets, sys
json.dump(dict(test_origin=sys.argv[1], owner_password=secrets.token_urlsafe(32)), sys.stdout)
PY
seed() {
  docker run --rm -i --network none --mount "$mount" --user 0:0 --entrypoint sh "$image" \
    -ec 'umask 077; next=$(mktemp /opt/data/options.XXXXXX); cat > "$next"; mv -f "$next" /opt/data/options.json' < "$1"
}
# Supervisor passes these values explicitly from the app manifest. No alternate
# entrypoint, test-only policy, pre-created origin map or gateway setup on the app.
yq -er '.environment | to_entries | .[] | .key + "=" + .value' hermes_agent/config.yaml >"$work/env"
mapfile -t app_env <"$work/env"
args=(); for assignment in "${app_env[@]}"; do args+=(--env "$assignment"); done
boot() {
  docker run -d --name "$app" --network "$net" --mount "$mount" --log-driver none \
    "$@" "${args[@]}" "$image" >/dev/null
}
seed "$work/options.json"
boot --add-host "supervisor:$gateway"
ip=$(docker inspect "$app" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
headers=(-H "Host: ${origin#*://}" -H "X-Ingress-Path: $prefix")
for _ in {1..120}; do
  code=$(curl --noproxy '*' -s --max-time 2 -o /dev/null -w '%{http_code}' "${headers[@]}" "http://$ip:8099/api/auth/me" || :)
  [[ $code != 401 ]] || break
  sleep 2
done
[[ $code == 401 ]] || { echo "Candidate did not reach anonymous 401 (HTTP $code)" >&2; exit 1; }
# The identical request from a non-Supervisor source must not reach the gateway.
code=$(docker exec "$app" curl --noproxy '*' -s --max-time 4 -o /dev/null -w '%{http_code}' "${headers[@]}" http://127.0.0.1:8099/api/auth/me)
[[ $code == 403 ]] || { echo 'Supervisor source ACL failed' >&2; exit 1; }
# Assert the protected server actually listens on loopback only, not a second
# v4/v6 interface. The classic dashboard must remain disabled.
listeners() {
  docker exec "$app" /opt/hermes/.venv/bin/python -c '
from pathlib import Path
import sys
sockets = [row.split()[1] for name in ("tcp", "tcp6") for row in Path("/proc/net/" + name).read_text().splitlines()[1:] if row.split()[3] == "0A"]
ports = {int(item.split(":")[1], 16): [] for item in sockets}
for item in sockets:
    addr, port = item.split(":"); ports[int(port, 16)].append(addr)
assert 9119 not in ports, "classic dashboard still listening"
if sys.argv[1] == "on":
    assert ports.get(9120) == ["0100007F"], "Webapp not bound exclusively to IPv4 loopback"
else:
    assert 9120 not in ports, "Webapp still listening without both settings"
' "$1"
}
listeners on
for _ in {1..45}; do
  state=$(docker inspect "$app" --format '{{.State.Health.Status}}')
  [[ $state != healthy ]] || break
  sleep 2
done
[[ $state == healthy ]] || { echo "Candidate Docker healthcheck: $state" >&2; exit 1; }
python3 .github/workflows/webapp-test-browser.py "$ip" "$work/options.json"
# Reuse the previously configured data volume: old policy must not reactivate
# the listener after either required option is cleared. Wait for init to finish
# (or abort), rather than validating an unopened port before the app has booted.
for key in owner_password test_origin; do
  docker rm -fv "$app" >/dev/null
  python3 - "$key" "$work/options.json" >"$work/incomplete.json" <<'PY'
import json, sys
with open(sys.argv[2]) as source: opts = json.load(source)
opts[sys.argv[1]] = ''
json.dump(opts, sys.stdout)
PY
  seed "$work/incomplete.json"
  boot --add-host "supervisor:$gateway"
  ready=false
  for _ in {1..120}; do
    if [[ $(docker inspect "$app" --format '{{.State.Running}}') == false ]]; then ready=true; break; fi
    if docker exec "$app" pgrep -fx 'sleep infinity' >/dev/null 2>&1; then ready=true; break; fi
    sleep 2
  done
  [[ $ready == true ]] || { echo "No completed boot or refusal with $key missing" >&2; exit 1; }
  if [[ $(docker inspect "$app" --format '{{.State.Running}}') == true ]]; then
    listeners off
  fi
  echo "No gateway after restart without $key"
done

# Valid settings alone must not open ingress when Supervisor is absent. Wait
# for the protected backend itself before checking, not an arbitrary sleep.
docker rm -fv "$app" >/dev/null
seed "$work/options.json"
boot
for _ in {1..120}; do
  if [[ $(docker inspect "$app" --format '{{.State.Running}}') == false ]]; then
    echo 'Container refused boot without Supervisor address'; exit 0
  fi
  if docker exec "$app" curl --noproxy '*' -fs --max-time 2 http://127.0.0.1:9120/api/health >/dev/null; then break; fi
  sleep 2
done
listeners on
ip=$(docker inspect "$app" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
if curl --noproxy '*' -s --max-time 4 -o /dev/null "${headers[@]}" "http://$ip:8099/api/auth/me"; then
  echo 'Ingress unexpectedly listening without a Supervisor address' >&2; exit 1
fi
echo 'No ingress without Supervisor address'
