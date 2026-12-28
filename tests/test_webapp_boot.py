"""The Webapp policy is rebuilt outside the writable gateway home."""
import json
import os
from pathlib import Path
import runpy
import subprocess

import pytest

ROOTFS = Path(__file__).resolve().parents[1] / 'hermes_agent/rootfs'
PROVISION = ROOTFS / 'usr/local/lib/hermes-ingress/webapp.py'


def write_options(home, options):
    path = home / 'options.json'
    path.touch(mode=0o600)
    path.write_text(json.dumps(options))


def test_private_deployment_token_rotates_without_changing_user_data(tmp_path):
    provision = runpy.run_path(str(PROVISION))['provision']
    home, policy = tmp_path / 'data', tmp_path / 'managed'
    home.mkdir()
    policy.mkdir()
    previous = None
    for options in ({}, dict(ha_url='https://old.invalid', owner_password='FAKE-TEST-retired',
                             openrouter_api_key='FAKE-TEST-key', ha_token='FAKE-TEST-token')):
        write_options(home, options)
        seeds = provision(home, policy)
        assert seeds == {key: options.get(key) for key in ('openrouter_api_key', 'ha_token')}
        cfg = json.loads((policy / 'config.yaml').read_text())
        assert cfg['webapp'] == dict(host='127.0.0.1', port=9120, enabled=True, public_url='http://hermes.invalid')
        assert cfg['dashboard']['session_token_auth']['enabled'] is True
        token = (policy / 'session-token').read_text().strip()
        assert len(token) >= 43 and token != previous
        previous = token
        assert (policy / 'token.conf').read_text() == f'set $deployment_token "{token}";\n'
        env = dict(line.split('=', 1) for line in (policy / '.env').read_text().splitlines())
        assert env == {'HERMES_CONFIG_BACKEND': 'file',
                       'HERMES_DASHBOARD_SESSION_TOKEN': f'file:{policy}/session-token'}
        for path in policy.iterdir():
            assert path.stat().st_mode & 0o027 == 0
            assert not any(value in path.read_text() for value in options.values())
        assert list(home.iterdir()) == [home / 'options.json']
        assert json.loads((home / 'options.json').read_text()) == options


def test_mobile_credential_is_opt_in_stable_and_revocable(tmp_path, capsys):
    provision = runpy.run_path(str(PROVISION))['provision']
    policy = tmp_path / 'managed'
    policy.mkdir()
    certs = tmp_path / 'certs'
    certs.mkdir()
    key, cert = certs / 'privkey.pem', certs / 'fullchain.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                    '-subj', '/CN=localhost', '-keyout', key, '-out', cert],
                   check=True, capture_output=True)
    token = 'FAKE-TEST-' + 'abcdef0123456789' * 3
    other = token + '-rotated'

    def boot(enabled, secret, **extra):
        write_options(tmp_path, dict(mobile_enabled=enabled, mobile_token=secret, **extra))
        assert provision(tmp_path, policy, certs) == {'ha_token': extra.get('ha_token'),
                                                     'openrouter_api_key': None}
        err = capsys.readouterr().err
        assert token not in err
        return (policy / 'session-token').read_text().strip()

    for secret in (token, token, other):
        assert boot(True, secret) == secret
        assert 'mobile.nginx' in (policy / 'mobile.conf').read_text()
        assert (policy / 'privkey.pem').stat().st_mode & 0o077 == 0
    for enabled, secret in [(False, other), ('true', token), (True, None), (True, ''),
                            (True, 'short'), (True, token + '\n'), (True, token + '";')]:
        assert boot(enabled, secret) not in (token, other, secret)
        assert not (policy / 'mobile.conf').exists()
        assert not (policy / 'privkey.pem').exists()
    assert boot(True, token, ha_token=token) != token
    assert boot(True, token) == token
    key.write_text('broken')
    assert boot(True, token) != token
    assert not (policy / 'mobile.conf').exists()
    key.unlink()
    assert boot(True, token) != token
    assert not (policy / 'mobile.conf').exists()


def test_refuse_mutable_or_linked_options(tmp_path):
    opts = tmp_path / 'options.json'
    data = tmp_path / 'untrusted'
    data.write_text('{}')
    fn = runpy.run_path(str(PROVISION))['read_options']
    opts.symlink_to(data)
    with pytest.raises(OSError):
        fn(tmp_path)
    opts.unlink()
    opts.hardlink_to(data)
    with pytest.raises(ValueError):
        fn(tmp_path)
    data.unlink()
    opts.chmod(0o666)
    with pytest.raises(ValueError):
        fn(tmp_path)


def test_image_provisions_before_stock_s6_and_seeds_existing_provider_options():
    dockerfile = (ROOTFS.parent / 'Dockerfile').read_text()
    entry = ROOTFS / 'usr/local/bin/hermes-webapp-entrypoint'
    assert f'ENTRYPOINT ["/{entry.relative_to(ROOTFS)}"]' in dockerfile
    command = entry.read_text()
    assert command.index('webapp.py') < command.index('exec /opt/hermes/docker/entrypoint-dispatch.sh')
    assert 'HERMES_MANAGED_DIR=/etc/hermes-webapp/policy' in dockerfile
    assert '9120' in dockerfile.split('HEALTHCHECK')[1]
    proxy = (ROOTFS / 'etc/s6-overlay/s6-rc.d/ingress-proxy/run').read_text()
    assert '/etc/hermes-webapp/nginx.conf' in proxy
    assert '/etc/nginx/nginx.conf' not in proxy
    assert (ROOTFS / 'etc/cont-init.d/50-hermes-app-options').exists()
    assert 'CMD ["gateway", "run"]' in dockerfile


def test_dispatch_gets_only_the_managed_file_reference_on_valid_boot(tmp_path):
    home, policy = tmp_path / 'home', tmp_path / 'policy'
    home.mkdir()
    policy.mkdir()
    script = tmp_path / 'webapp.py'
    script.write_text(PROVISION.read_text().replace("Path('/opt/data')", f'Path({str(home)!r})')
                      .replace("Path('/etc/hermes-webapp/policy')", f'Path({str(policy)!r})'))
    entry = (ROOTFS / 'usr/local/bin/hermes-webapp-entrypoint').read_text()
    entry = entry.replace('/usr/local/lib/hermes-ingress/webapp.py', str(script))
    script.write_text(script.read_text().replace('/run/hermes-bootstrap.json', str(tmp_path / 'bootstrap.json')))
    entry = entry.replace('/etc/hermes-webapp/policy', str(policy))
    entry = entry.replace('/opt/hermes/docker/entrypoint-dispatch.sh', '/bin/sh')
    dispatcher = tmp_path / 'dispatch.sh'
    dispatcher.write_text('touch "$1" && test "$HERMES_DASHBOARD_SESSION_TOKEN" = "$2"\n')
    started = tmp_path / 'dispatcher-ran'
    env = {'PATH': os.defpath, 'HERMES_DASHBOARD_SESSION_TOKEN': 'FAKE-TEST-stale-launch-value'}
    for options in ({}, None, [], 'invalid'):
        started.unlink(missing_ok=True)
        write_options(home, options)
        result = subprocess.run(['sh', '-c', entry, 'entrypoint', dispatcher, started,
                                 f'file:{policy}/session-token'], env=env, capture_output=True)
        assert (result.returncode == 0) == isinstance(options, dict) == started.exists()
        token = (policy / 'session-token').read_bytes().strip()
        assert token not in result.stdout + result.stderr
