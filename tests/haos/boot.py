"""Read private VM signals; print only fixed receipts, never guest-controlled text."""
import http.client
import json
from pathlib import Path
import shutil
import sys
import time


MARKERS = {
    b'BdsDxe: loading Boot': 'firmware-disk-load',
    b'GRUB': 'bootloader', b'Linux version ': 'kernel',
    b'Home Assistant OS ': 'haos', b'homeassistant login:': 'guest-login',
    b'vda: vda1': 'installed-partitions', b'hassos-data': 'data-partition',
    b'Network is Online': 'network-online', b'eth0: Link is Up': 'network-link',
    b'Kernel panic': 'kernel-panic', b'No bootable device': 'firmware-no-device',
    b'out of memory': 'out-of-memory', b'no space left on device': 'guest-storage-full',
    b'Downloading docker image': 'supervisor-image-fetch',
    b'Installing Home Assistant': 'core-install', b'Name does not resolve': 'dns-failure',
    b'network is unreachable': 'network-unreachable', b'TLS handshake timeout': 'tls-timeout',
    b'too many requests': 'rate-limited', b'Cannot install': 'install-error',
}


def classify(data):
    return {stage for marker, stage in MARKERS.items() if marker in data}


def fresh(data):
    try:
        steps = json.loads(data)
    except (UnicodeError, ValueError):
        return False
    return isinstance(steps, list) and any(isinstance(s, dict) and s.get('step') == 'user'
                                           and s.get('done') is False for s in steps)


def get(port, path):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=1.5)
    try:
        conn.request('GET', path)
        res = conn.getresponse()
        return res.status, res.read(131072)
    except (OSError, http.client.HTTPException):
        return 0, b''
    finally:
        conn.close()


def monitor(pid):
    seen = set()
    def receipt(label):
        if label not in seen:
            print('VM:', label, flush=True)
            seen.add(label)
    deadline = time.monotonic() + 30 * 60
    with Path('serial.private').open('rb') as serial:
        tail = b''
        while time.monotonic() < deadline:
            proc = Path('/proc') / str(pid) / 'stat'
            if not proc.exists() or (stats := proc.read_text().split())[2] == 'Z':
                receipt('emulator-exited')
                return 1
            if int(stats[13]) + int(stats[14]) > 50:
                receipt('emulator-consuming-cpu')
            if shutil.disk_usage('.').free < 2 * 1024**3:
                receipt('runner-storage-low')
                return 1
            chunk = tail + serial.read(1024 * 1024)
            tail = chunk[-128:]
            for label in sorted(classify(chunk)):
                receipt(label)
            legacy, old = get(18124, '/api/onboarding')
            if legacy in (301, 302, 307, 308):
                receipt('legacy-port-redirect')
            status, new = get(18123, '/api/onboarding')
            if status:
                receipt('guest-port-80-http')
            if status == 200 and fresh(new):
                receipt('fresh-core-port-80')
                return 0
            if legacy == 200 and fresh(old):
                receipt('fresh-core-legacy-only')
                return 1
            if get(14357, '/')[1].find(b'<title>Home Assistant observer</title>') >= 0:
                receipt('observer-http')
            if status == 401 and get(18123, '/supervisor-api/supervisor/ping')[0] == 200:
                receipt('landing-supervisor-ping')
                for label in sorted(classify(get(18123, '/supervisor-api/supervisor/logs')[1])):
                    receipt(label)
            time.sleep(8)
    receipt('core-readiness-deadline')
    return 1


if __name__ == '__main__':
    sys.exit(monitor(int(sys.argv[1])))
