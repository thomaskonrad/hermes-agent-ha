"""Provision the Home Assistant's administrator-managed Hermes policy before /init.

Only stdlib in this root process (-IS); never import code from a Hermes home.
The output directory is installed root:hermes, setgid, not group writable.
"""
import base64
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
import secrets
import stat
import sys
from urllib.parse import urlsplit


def read_options(home):
    # The original root-side bootstrap reader: anchor the name to a directory fd.
    directory = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open('options.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            st = os.fstat(fd)
            # Before /init the Supervisor owns its file. Do not trust a file
            # substituted by the runtime user in a previously used data volume.
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_nlink != 1 or st.st_mode & 0o022:
                raise ValueError('unsafe options file')
            data = stream.read(65537)
            if len(data) > 65536:
                raise ValueError('oversized options file')
            return json.loads(data)
    finally:
        os.close(directory)


LAN = tuple(map(ipaddress.ip_network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7')))
DNS = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')


def browser_authority(origin):
    # Accept only canonical browser origins. Never interpolate arbitrary text in nginx.
    url = urlsplit(origin)
    host = url.hostname or ''
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not DNS.fullmatch(host) or len(host) > 253 or host.endswith('.localhost') or (url.scheme == 'http' and not host.endswith('.local')):
            raise ValueError('invalid HA hostname') from None
        authority = host
    else:
        if (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_reserved or ip.is_link_local
                or '%' in host or getattr(ip, 'ipv4_mapped', None) or (url.scheme == 'http' and not any(ip in net for net in LAN))):
            raise ValueError('invalid HA address')
        authority = f'[{ip}]' if ip.version == 6 else str(ip)
    if url.port is not None and url.port not in (0, {'http': 80, 'https': 443}.get(url.scheme)):
        authority += f':{url.port}'
    if url.scheme not in ('http', 'https') or origin != f'{url.scheme}://{authority}':
        raise ValueError('not a canonical HA origin')
    return authority


def provision(home, policy):
    # The map doubles as the activation marker. Do not retain it across attempts.
    origin_map = policy / 'webapp-origins.map'
    origin_map.unlink(missing_ok=True)
    options = read_options(home)
    origin, password = options['ha_url'], options['owner_password']
    if not isinstance(origin, str) or not isinstance(password, str):
        raise ValueError('invalid options')
    authority = browser_authority(origin)
    if not (16 <= len(password) and len(password.encode()) <= 1024 and len(set(password)) >= 8 and password.isprintable()):
        raise ValueError('use a separate generated owner password')
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    password_hash = 'scrypt$16384$8$1$' + '$'.join(base64.b64encode(x).decode() for x in (salt, dk))
    policy_doc = {
        'webapp': {'enabled': True, 'host': '127.0.0.1', 'port': 9120, 'public_url': origin},
        'dashboard': {'session_token_auth': {'enabled': False}},
    }
    # The directory is root-controlled and no services are up. Create fresh files
    # (including a new login generation) rather than modifying old inodes.
    for name, text in (
        ('config.yaml', json.dumps(policy_doc)),
        ('.env', 'HERMES_CONFIG_BACKEND=file\n'
                 'HERMES_DASHBOARD_BASIC_AUTH_USERNAME=hermes\n'
                 'HERMES_DASHBOARD_BASIC_AUTH_PASSWORD=\n'
                 f'HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH={password_hash}\n'
                 f'HERMES_DASHBOARD_BASIC_AUTH_SECRET={secrets.token_hex(32)}\n'),
        (origin_map.name, f'"{authority}" "{origin}";\n'),
    ):
        path = policy / name
        path.unlink(missing_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640), 'w') as stream:
            stream.write(text)
    return {key: options.get(key) for key in ('openrouter_api_key', 'ha_token')}


if __name__ == '__main__':
    try:
        seeds = provision(Path('/opt/data'), Path('/etc/hermes-webapp/policy'))
        with open('/run/hermes-bootstrap.json', 'w', opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW, 0o600)) as stream:
            json.dump(seeds, stream)
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        sys.exit('Hermes Webapp could not start. Check the Home Assistant URL and Hermes password in the app configuration.')
