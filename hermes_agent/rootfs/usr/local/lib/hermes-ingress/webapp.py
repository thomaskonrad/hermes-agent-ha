"""Provision the Home Assistant's administrator-managed Hermes policy before /init.

Only stdlib in this root process (-IS); never import code from a Hermes home.
The output directory is installed root:hermes, setgid, not group writable.
"""
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys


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


def mobile_token(options, policy):
    # Never leave a previous listener enabled after a restart or failed setup.
    include = policy / 'mobile.conf'
    include.unlink(missing_ok=True)
    if options.get('mobile_enabled') is not True:
        return None
    token = options.get('mobile_token')
    if (not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9]{64}', token)
            or token in (options.get('ha_token'), options.get('openrouter_api_key'))):
        print('Mobile access disabled: use a dedicated gateway token of exactly 64 '
              'random characters (A-Z, a-z, 0-9).', file=sys.stderr)
        return None
    include.write_text('include /etc/hermes-webapp/mobile.nginx;\n')
    return token


def provision(home, policy):
    options = read_options(home)
    if not isinstance(options, dict):
        raise ValueError('invalid options')

    # A non-loopback public URL keeps the upstream authentication gate on.
    # This authority names the private proxy hop only. It is never dialled.
    config = {
        'webapp': {'enabled': True, 'host': '127.0.0.1', 'port': 9120,
                   'public_url': 'http://hermes.invalid'},
        'dashboard': {'session_token_auth': {'enabled': True}},
    }
    # Stock Hermes accepts one deployment token. With mobile access off,
    # retain the ephemeral, internal-only credential on every boot.
    token = mobile_token(options, policy) or secrets.token_urlsafe(32)
    for name, text in (
        ('config.yaml', json.dumps(config)),
        ('.env', 'HERMES_CONFIG_BACKEND=file\n'
                 f'HERMES_DASHBOARD_SESSION_TOKEN=file:{policy}/session-token\n'),
        ('session-token', token + '\n'),
        ('token.conf', f'set $deployment_token "{token}";\n'),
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
    except (OSError, TypeError, ValueError, RecursionError):
        sys.exit('Hermes could not start securely. Check the app settings and data permissions.')
