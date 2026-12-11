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
# Refuse to test a different revision than the one the guest store will install.
verify_head() {
  [[ $GITHUB_REF_NAME == verify-haos-delegation-stage ]]
  [[ $(git -C "$root" rev-parse HEAD) == "$GITHUB_SHA" ]]
  [[ $(git -C "$root" ls-remote origin "refs/heads/$GITHUB_REF_NAME" | cut -f1) == "$GITHUB_SHA" ]]
}
verify_head
url=https://github.com/home-assistant/operating-system/releases/download/18.4/haos_ova-18.4.qcow2.xz
curl -fsSL --retry 2 "$url" -o disk.qcow2.xz
printf '%s  disk.qcow2.xz\n' 756ec485b1b153099ca53e88a5eebd63a801d56b791afe5c6d63ef94a35dc02d | sha256sum -c -
# Observe the runner's default access; never change KVM ownership, mode or ACL.
if [[ -c /dev/kvm && -r /dev/kvm && -w /dev/kvm ]]; then
  echo 'VM: kvm-accessible'
  engine=(-accel kvm -cpu host)
else
  echo 'Using unprivileged QEMU software emulation (TCG); no KVM access needed.'
  engine=(-accel tcg,thread=multi -cpu max)
fi
xz -d disk.qcow2.xz
qemu-img resize disk.qcow2 48G
cp /usr/share/OVMF/OVMF_VARS_4M.fd vars.fd
: >serial.private
qemu-system-x86_64 -machine q35 "${engine[@]}" -smp 2 -m 5G \
  -drive if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
  -drive if=pflash,format=raw,unit=1,file=vars.fd \
  -drive file=disk.qcow2,if=virtio,format=qcow2,discard=unmap \
  -netdev user,id=nat,hostfwd=tcp:127.0.0.1:18123-:80,hostfwd=tcp:127.0.0.1:18124-:8123,hostfwd=tcp:127.0.0.1:14357-:4357 -device virtio-net-pci,netdev=nat \
  -device virtio-rng-pci -display none -monitor none -serial file:serial.private </dev/null >qemu.private 2>&1 &
vm=$!
python3 -u "$root/tests/haos/boot.py" "$vm"
echo 'PASS: fresh Core onboarding on HAOS guest'
"$RUNNER_TEMP/venv/bin/python" -u "$root/tests/haos/acceptance.py"
verify_head
