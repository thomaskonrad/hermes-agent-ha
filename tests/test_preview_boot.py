"""The preview's policy is rebuilt outside the writable gateway home."""
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import secrets
import subprocess

import pytest

ROOTFS = Path(__file__).resolve().parents[1] / 'hermes_agent/rootfs'
PROVISION = ROOTFS / 'usr/local/lib/hermes-ingress/preview.py'


def write_options(home, options):
    path = home / 'options.json'
    path.touch(mode=0o600)
    path.write_text(json.dumps(options))


def test_provisions_one_gated_origin_without_persisting_plaintext(tmp_path):
    assert PROVISION.is_file(), 'missing preview provisioner'
    password = secrets.token_urlsafe(32)
    opts = tmp_path / 'data'
    policy = tmp_path / 'managed'
    opts.mkdir()
    policy.mkdir()
    origin = 'https://panel.example.invalid:8443'
    write_options(opts, dict(owner_password=password, test_origin=origin))
    runpy.run_path(str(PROVISION))['provision'](opts, policy)
    cfg = json.loads((policy / 'config.yaml').read_text())
    assert cfg['webapp'] == dict(host='127.0.0.1', port=9120, enabled=True, public_url=origin)
    assert (policy / 'webapp-origins.map').read_text() == f'"panel.example.invalid:8443" "{origin}";\n'
    env = dict(line.split('=', 1) for line in (policy / '.env').read_text().splitlines())
    assert env['HERMES_DASHBOARD_BASIC_AUTH_USERNAME'] == 'hermes'
    assert env['HERMES_CONFIG_BACKEND'] == 'file'
    assert cfg['dashboard']['session_token_auth']['enabled'] is False
    scheme, n, r, p, salt, digest = env['HERMES_DASHBOARD_BASIC_AUTH_PASSWORD_HASH'].split('$')
    assert scheme == 'scrypt'
    assert hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32) == base64.b64decode(digest)
    assert not any(password in path.read_text() for path in policy.iterdir())
    assert (policy / '.env').stat().st_mode & 0o027 == 0
    assert list(opts.iterdir()) == [opts / 'options.json']


def test_empty_pair_revokes_configured_policy_without_minting_a_credential(tmp_path):
    provision = runpy.run_path(str(PROVISION))['provision']
    data, policy = tmp_path / 'data', tmp_path / 'policy'
    data.mkdir()
    policy.mkdir()
    write_options(data, dict(test_origin='https://ha.example.org', owner_password=secrets.token_urlsafe(32)))
    provision(data, policy)
    write_options(data, dict(test_origin='', owner_password=''))
    assert provision(data, policy) == 'pending'
    assert not list(policy.iterdir())
    assert list(data.iterdir()) == [data / 'options.json']


def test_refuse_mutable_or_linked_options(tmp_path):
    opts = tmp_path / 'options.json'
    data = tmp_path / 'untrusted'
    data.write_text(json.dumps(dict(test_origin='https://ha.example.org', owner_password=secrets.token_urlsafe(32))))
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


@pytest.mark.parametrize('bad', [
    {}, {'owner_password': ''}, {'owner_password': 'too-short'}, {'owner_password': 'x' * 40},
    *({'test_origin': value} for value in (
        'http://8.8.8.8', 'http://ha.example.org', 'https://localhost', 'https://ha.localhost',
        'https://127.1', 'https://127.0.0.2', 'https://2130706433', 'https://[::1]',
        'https://[::ffff:127.0.0.1]', 'https://ha.example.org/path', 'https://ha.example.org#',
        'https://user@ha.example.org', 'https://ha.example.org;include', 'https://$http_host',
        'https://*.example.org', 'https://ha.example.org,https://two.example.org',
    )),
])
def test_invalid_options_revoke_previous_activation(tmp_path, bad):
    origin_map = tmp_path / 'webapp-origins.map'
    origin_map.touch()
    options = dict(test_origin='https://panel.example.invalid', owner_password=secrets.token_urlsafe(32))
    write_options(tmp_path, (options | bad) if bad else {})
    with pytest.raises((KeyError, ValueError)):
        runpy.run_path(str(PROVISION))['provision'](tmp_path, tmp_path)
    assert not origin_map.exists()


@pytest.mark.parametrize('origin', ['http://192.168.10.2:8123', 'http://[fd01::2]:8123',
                                    'https://ha.example.org', 'https://10.1.2.3'])
def test_accept_canonical_origin(tmp_path, origin):
    write_options(tmp_path, dict(test_origin=origin, owner_password=secrets.token_urlsafe(32)))
    runpy.run_path(str(PROVISION))['provision'](tmp_path, tmp_path)
    assert json.loads((tmp_path / 'config.yaml').read_text())['webapp']['public_url'] == origin


def test_image_provisions_before_stock_s6_and_enables_only_preview():
    dockerfile = (ROOTFS.parent / 'Dockerfile').read_text()
    entry = ROOTFS / 'usr/local/bin/hermes-webapp-test-entrypoint'
    assert f'ENTRYPOINT ["/{entry.relative_to(ROOTFS)}"]' in dockerfile
    command = entry.read_text()
    assert command.index('preview.py') < command.index('exec /opt/hermes/docker/entrypoint-dispatch.sh')
    assert 'HERMES_MANAGED_DIR=/etc/hermes-webapp/policy' in dockerfile
    assert '9120' in dockerfile.split('HEALTHCHECK')[1]
    proxy = (ROOTFS / 'etc/s6-overlay/s6-rc.d/ingress-proxy/run').read_text()
    assert '/etc/hermes-webapp/nginx.conf' in proxy
    assert '/etc/nginx/nginx.conf' not in proxy
    assert not (ROOTFS / 'etc/cont-init.d/50-hermes-app-options').exists()
    assert 's6-setuidgid hermes' in (ROOTFS / 'etc/cont-init.d/01-webapp-test-start').read_text()


def test_pending_entrypoint_never_dispatches_hermes(tmp_path):
    data, policy = tmp_path / 'data', tmp_path / 'policy'
    data.mkdir()
    policy.mkdir()
    write_options(data, dict(test_origin='', owner_password=''))
    script = tmp_path / 'preview.py'
    script.write_text(PROVISION.read_text().replace("Path('/opt/data')", f'Path({str(data)!r})')
                      .replace("Path('/etc/hermes-webapp/policy')", f'Path({str(policy)!r})'))
    entry = (ROOTFS / 'usr/local/bin/hermes-webapp-test-entrypoint').read_text()
    entry = entry.replace('/usr/local/lib/hermes-ingress/preview.py', str(script))
    entry = entry.replace('/usr/local/bin/hermes-delegation-pending', '/usr/bin/true')
    entry = entry.replace('/opt/hermes/docker/entrypoint-dispatch.sh', '/usr/bin/touch')
    started = tmp_path / 'dispatcher-ran'
    result = subprocess.run(['sh', '-c', entry, 'entrypoint', str(started)], capture_output=True)
    assert result.returncode == 0
    assert not started.exists()


def test_bad_restart_never_reaches_dispatcher(tmp_path):
    home, policy = tmp_path / 'home', tmp_path / 'policy'
    home.mkdir()
    policy.mkdir()
    script = tmp_path / 'preview.py'
    script.write_text(PROVISION.read_text().replace("Path('/opt/data')", f'Path({str(home)!r})')
                      .replace("Path('/etc/hermes-webapp/policy')", f'Path({str(policy)!r})'))
    entry = (ROOTFS / 'usr/local/bin/hermes-webapp-test-entrypoint').read_text()
    entry = entry.replace('/usr/local/lib/hermes-ingress/preview.py', str(script))
    entry = entry.replace('/opt/hermes/docker/entrypoint-dispatch.sh', '/usr/bin/touch')
    started = tmp_path / 'dispatcher-ran'
    password = secrets.token_urlsafe(32)
    for origin in ('https://ha.example.org', ''):
        started.unlink(missing_ok=True)
        write_options(home, dict(test_origin=origin, owner_password=password))
        result = subprocess.run(['sh', '-c', entry, 'entrypoint', str(started)], capture_output=True)
        assert (result.returncode == 0) == bool(origin) == started.exists()
        assert (policy / 'webapp-origins.map').exists() == bool(origin)
        assert password.encode() not in result.stdout + result.stderr


def test_proxy_checks_current_gateway_on_every_request(tmp_path, monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    import test_webapp_proxy as fixture

    module = Path(os.environ.get('NGINX_JS_MODULE', '/usr/lib/nginx/modules/ngx_http_js_module.so'))
    if not module.exists():
        pytest.skip('requires the image nginx njs module')

    gate = ROOTFS / 'etc/hermes-webapp/owner-gate.nginx'
    assert gate.exists(), 'no live owner-mode check before forwarding'
    status, redirect = 302, '/login'
    providers = [{'name': 'basic', 'supports_password': True}]
    hits = []

    class Gateway(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/auth/login?provider=basic':
                assert self.headers.get('Cookie') is None
                self.send_response(status)
                if redirect:
                    self.send_header('Location', redirect)
            elif self.path == '/api/auth/providers':
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'providers': providers}).encode())
                return
            else:
                hits.append(self.path)
                self.send_response(200)
            self.end_headers()

        def log_message(self, format, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Gateway) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            templates = tmp_path / 'templates'
            templates.mkdir()
            for path in fixture.CONF.glob('*.conf'):
                text = path.read_text()
                if path.name == 'nginx.conf':
                    text = f'load_module {module};\n' + text
                (templates / path.name).write_text(text)
            monkeypatch.setattr(fixture, 'CONF', templates)
            test_gate = tmp_path / gate.name
            test_gate.write_text(gate.read_text().replace('/etc/hermes-webapp', str(tmp_path)))
            js = gate.with_suffix('.js')
            (tmp_path / js.name).write_text(js.read_text().replace('127.0.0.1:9120', f'127.0.0.1:{server.server_port}'))
            acl = f'allow 127.0.0.1;\ndeny all;\ninclude {test_gate};\n'
            with fixture.running_proxy(tmp_path, server, acl=acl) as request:
                assert request('/data', headers={'Cookie': 'dummy=1'})[0] == 200
                for path in ('/webapp/launch', '/webapp/window-session', '/api/webapp/window-ticket'):
                    assert request(path)[0] == 403
                for status, redirect in ((403, ''), (200, ''), (302, 'https://other.invalid/login'), (404, '')):
                    assert request('/data')[0] >= 400
                status, redirect = 302, '/login'
                providers.clear()
                assert request('/data')[0] >= 400
            assert hits == ['/data']
        finally:
            server.shutdown()
            worker.join()
