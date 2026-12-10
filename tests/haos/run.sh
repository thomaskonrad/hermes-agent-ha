#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$PWD
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_ARCH:-} == X64 ]]
work=$(mktemp -d "$RUNNER_TEMP/haos.XXXXXXXX")
cd "$work"
vm=''
cleanup() { if [[ -n $vm ]]; then kill "$vm" 2>/dev/null || true; wait "$vm" || true; fi; rm -rf "$work"; }
trap cleanup EXIT
url=https://github.com/home-assistant/operating-system/releases/download/18.4/haos_ova-18.4.qcow2.xz
curl -fsSL --retry 2 "$url" -o disk.qcow2.xz
printf '%s  disk.qcow2.xz\n' 756ec485b1b153099ca53e88a5eebd63a801d56b791afe5c6d63ef94a35dc02d | sha256sum -c -
# Observe the runner's default access; never change KVM ownership, mode or ACL.
if [[ -c /dev/kvm && -r /dev/kvm && -w /dev/kvm ]]; then
  engine=(-accel kvm -cpu host)
else
  echo 'Using unprivileged QEMU software emulation (TCG); no KVM access needed.'
  engine=(-accel tcg,thread=multi -cpu max)
fi
xz -d disk.qcow2.xz
qemu-img resize disk.qcow2 48G
cp /usr/share/OVMF/OVMF_VARS_4M.fd vars.fd
qemu-system-x86_64 -machine q35 "${engine[@]}" -smp 2 -m 5G \
  -drive if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
  -drive if=pflash,format=raw,unit=1,file=vars.fd \
  -drive file=disk.qcow2,if=virtio,format=qcow2,discard=unmap \
  -netdev user,id=nat,hostfwd=tcp:127.0.0.1:18123-:8123 -device virtio-net-pci,netdev=nat \
  -device virtio-rng-pci -display none -monitor none -serial none </dev/null >/dev/null &
vm=$!
for _ in {1..300}; do
  kill -0 "$vm"
  if curl -fs --max-time 3 http://127.0.0.1:18123/api/onboarding | jq -e 'any(.[]; .step == "user" and .done == false)' >/dev/null 2>&1; then
    echo 'PASS: fresh Core onboarding on HAOS guest'
    exec_test=true
    break
  fi
  sleep 5
done
[[ ${exec_test:-false} == true ]] || { echo 'BLOCK: Core onboarding did not become ready'; exit 1; }
"$RUNNER_TEMP/venv/bin/python" -u "$root/tests/haos/acceptance.py"