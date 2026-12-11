"""Exercise the candidate config with stock nginx and an isolated loopback upstream."""

from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
import re
import shutil
import socket
import subprocess
import threading
import time

import pytest


CONF = Path(__file__).resolve().parents[1] / 'hermes_agent/rootfs/etc/hermes-webapp'
PREFIX = '/api/hassio_ingress/disposable-test'
HOST = 'panel.example.invalid:8443'
ORIGIN = 'https://' + HOST
CSP = 'Content-Security-Policy'
DENY = "frame-ancestors 'none'"
SELF = "frame-ancestors 'self'"


class GatewayServer(ThreadingHTTPServer):
    reply: tuple[int, list[tuple[str, str]], bytes] = (200, [], b'fixture')
    requests: list[tuple[str, dict[str, str], bytes]]


class Gateway(BaseHTTPRequestHandler):
    def do_GET(self):
        server = cast(GatewayServer, self.server)
        server.requests.append((self.path, dict(self.headers.items()),
                                self.rfile.read(int(self.headers.get('Content-Length', 0)))))
        status, headers, body = server.reply
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, format, *args):
        pass


@contextmanager
def running_proxy(tmp, gateway, *, configure_origin=True, acl='allow 127.0.0.1;\ndeny all;\n', version=None):
    # Only the test's transport endpoints and absolute container paths change.
    # No test mode, environment expansion, DNS or external listeners in the config.
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    assert (CONF / 'nginx.conf').is_file(), 'missing dedicated webapp nginx config'
    nginx = shutil.which('nginx') or '/usr/sbin/nginx'
    runtime = tmp / 'runtime'
    runtime.mkdir(exist_ok=True)
    (runtime / 'supervisor-access.conf').write_text(acl)
    for src in CONF.glob('*.conf'):
        text = src.read_text()
        # Refuse to test if a changed template could open a non-loopback listener
        # or silently point this fixture at the real gateway.
        assert all(line == 'listen 8099 default_server;' for line in
                   re.findall(r'^\s*(listen\s+[^;]+;)', text, re.M))
        assert all(target == 'http://127.0.0.1:9120' for target in
                   re.findall(r'\bproxy_pass\s+([^;]+);', text))
        config = (text.replace('/etc/hermes-webapp', str(tmp))
                  .replace('/run/hermes-ingress', str(runtime))
                  .replace('listen 8099 ', f'listen 127.0.0.1:{port} ')
                  .replace('127.0.0.1:9120', f'127.0.0.1:{gateway.server_port}'))
        if version:
            config = config.replace('$nginx_version', version)
        (tmp / src.name).write_text(config)
    (runtime / 'webapp-origins.map').write_text(
        f'"{HOST}" "{ORIGIN}";\n' if configure_origin else '')
    cmd = [nginx, '-p', str(tmp), '-c', str(tmp / 'nginx.conf')]
    syntax = subprocess.run([*cmd, '-t'], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr
    proc = subprocess.Popen([*cmd, '-g', 'daemon off; master_process off;'], stderr=subprocess.PIPE)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                pytest.fail(proc.communicate()[1].decode())
            try:
                socket.create_connection(('127.0.0.1', port), timeout=.2).close()
                break
            except OSError:
                time.sleep(.02)
        else:
            pytest.fail('nginx did not listen')

        def request(path='/', *, method='GET', headers=None, source='127.0.0.1', body=None):
            conn = HTTPConnection('127.0.0.1', port, timeout=3, source_address=(source, 0))
            try:
                hdrs = {'Host': HOST, 'X-Ingress-Path': PREFIX} | (headers or {})
                conn.request(method, path, body=body, headers=hdrs)
                res = conn.getresponse()
                return res.status, res.headers, res.read()
            finally:
                conn.close()

        yield request
    finally:
        proc.kill()
        proc.communicate(timeout=5)


@pytest.fixture(scope='module')
def gateway():
    server = GatewayServer(('127.0.0.1', 0), Gateway)
    server.requests = []
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def proxy(tmp_path, gateway):
    gateway.reply = (200, [('Content-Type', 'text/html; charset=utf-8')], b'fixture')
    gateway.requests.clear()
    with running_proxy(tmp_path, gateway) as request:
        yield request


def test_pending_listener_serves_only_locked_status_for_supervisor(tmp_path, gateway, monkeypatch):
    pending = CONF / 'pending'
    assert (pending / 'nginx.conf').is_file(), 'missing isolated pending ingress listener'
    (tmp_path / 'pending').mkdir()
    shutil.copyfile(pending / 'status.html', tmp_path / 'pending/status.html')
    monkeypatch.setattr(__import__(__name__), 'CONF', pending)
    user = {'X-Remote-User-Id': 'a' * 32}
    gateway.requests.clear()
    with running_proxy(tmp_path, gateway) as request:
        status, headers, body = request('/', headers=user)
        assert status == 200 and b'hermes-delegation-pending' in body
        assert headers['Cache-Control'] == 'no-store' and headers['Set-Cookie'] is None
        assert request('/')[0] == 403
        assert request('/', headers=user, source='127.0.0.2')[0] == 403
        for path, method in [('/api/auth/me', 'GET'), ('/webapp/launch', 'GET'),
                             ('/api/webapp/socket-ticket?socket=gateway', 'POST'), ('/api/ws', 'GET')]:
            assert request(path, method=method, headers=user)[0] == 403
        assert not gateway.requests


def test_transport(tmp_path, gateway):
    gateway.requests.clear()
    gateway.reply = (200, [('Content-Type', 'application/json')], b'fixture')
    with running_proxy(tmp_path, gateway) as proxy:
        assert proxy('/api/auth/me?profile=default')[0] == 200
        assert proxy('/api/auth/me', source='127.0.0.2')[0] == 403
    (path, headers, _), = gateway.requests
    assert path == '/api/auth/me?profile=default'
    assert headers['Host'] == f'127.0.0.1:{gateway.server_port}'
    assert headers['X-Forwarded-Prefix'] == PREFIX


@pytest.mark.parametrize('path,method,headers', [
    ('/', 'GET', {'Host': 'foreign.example.invalid'}),
    ('/login', 'GET', {'X-Ingress-Path': ''}),
    ('/login', 'GET', {'X-Ingress-Path': '/api/hassio_ingress/a/../b'}),
    ('/login', 'GET', {'X-Ingress-Path': '//foreign.example.invalid/a'}),
    ('/api/auth/me', 'GET', {'Origin': 'https://foreign.example.invalid'}),
    ('/auth/password-login', 'POST', {}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket'}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Origin': 'null'}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Origin': 'http://' + HOST}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Origin': ORIGIN + ', ' + ORIGIN}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Origin': ORIGIN + '/'}),
    ('/api/ws', 'GET', {'Upgrade': 'other', 'Origin': ORIGIN}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Host': 'foreign.invalid', 'Origin': ORIGIN,
                        'X-Forwarded-Host': HOST, 'X-Forwarded-Proto': 'https'}),
])
def test_rejected_before_upstream(proxy, gateway, path, method, headers):
    assert proxy(path, method=method, headers=headers)[0] in (400, 403, 421)
    assert gateway.requests == []


def test_no_declared_origin_means_no_trusted_browser(tmp_path, gateway):
    gateway.requests.clear()
    with running_proxy(tmp_path, gateway, configure_origin=False) as proxy:
        assert proxy('/api/ws', headers={'Upgrade': 'websocket', 'Origin': ORIGIN,
                                         'X-Forwarded-Host': HOST,
                                         'X-Forwarded-Proto': 'https',
                                         'Sec-Fetch-Site': 'same-origin'})[0] == 403
    assert gateway.requests == []


def test_nginx_without_duplicate_header_joining_refuses_proxy(tmp_path, gateway):
    gateway.requests.clear()
    with running_proxy(tmp_path, gateway, version='1.22.1') as proxy:
        assert proxy('/')[0] == 503
    assert gateway.requests == []


def test_empty_supervisor_include_denies_every_source(tmp_path, gateway):
    gateway.requests.clear()
    with running_proxy(tmp_path, gateway, acl='') as proxy:
        assert proxy('/api/auth/me')[0] == 403
    assert gateway.requests == []


def test_proxy_passes_only_browser_headers(proxy, gateway):
    fake = 'FAKE-TEST-value'
    data = b'{"fixture":true}'
    status, _, _ = proxy('/auth/password-login', method='POST', body=data, headers={
        'Origin': ORIGIN, 'Cookie': 'fixture=session', 'Content-Type': 'application/json',
        'Sec-Fetch-Site': 'same-origin', 'X-Forwarded-Prefix': '/foreign',
        'X-Forwarded-Host': 'foreign.invalid', 'X-Forwarded-Proto': 'http',
        **dict.fromkeys(['Forwarded', 'X-Forwarded-For', 'X-Remote-User-Id',
                         'X-Hermes-Session-Token', 'Authorization', 'X-Arbitrary-Trust'], fake),
    })
    assert status == 200
    (_, headers, body), = gateway.requests
    assert fake not in headers.values()
    assert headers['Origin'] == ORIGIN and headers['Sec-Fetch-Site'] == 'same-origin'
    assert headers['Cookie'] == 'fixture=session' and headers['Content-Type'] == 'application/json'
    assert headers['X-Forwarded-Prefix'] == PREFIX and headers['X-Forwarded-Proto'] == 'https'
    assert headers.get('X-Forwarded-Host') != 'foreign.invalid'
    assert body == data


def test_websocket_upgrade_preserves_original_origin_and_protocol(proxy, gateway):
    gateway.reply = (101, [('Connection', 'upgrade'), ('Upgrade', 'websocket')], b'')
    status, _, _ = proxy('/api/ws', headers={
        'Upgrade': 'websocket', 'Connection': 'Upgrade', 'Origin': ORIGIN,
        'Sec-WebSocket-Protocol': 'fixture-protocol', 'Sec-WebSocket-Version': '13',
        'Sec-WebSocket-Key': 'FAKE-TEST-key',
    })
    assert status == 101
    (_, headers, _), = gateway.requests
    assert headers['Origin'] == ORIGIN
    assert headers['Upgrade'].lower() == 'websocket' and headers['Connection'].lower() == 'upgrade'
    assert headers['Sec-WebSocket-Protocol'] == 'fixture-protocol'
    assert headers['Sec-WebSocket-Version'] == '13' and headers['Sec-WebSocket-Key'] == 'FAKE-TEST-key'


BASE = "default-src 'none'; script-src 'sha256-FAKE-TEST-hash'"


@pytest.mark.parametrize('policy', [BASE + '; ' + DENY, DENY + '; ' + BASE,
                                    BASE + '; ' + DENY + "; worker-src 'none'"])
def test_only_root_frame_ancestors_changes(proxy, gateway, policy):
    body = b'<html>fixture bootstrap</html>'
    gateway.reply = (200, [('Content-Type', 'text/html; charset=utf-8'), (CSP, policy),
                           ('X-Content-Type-Options', 'nosniff')], body)
    status, headers, actual = proxy('/?profile=default')
    assert status == 200 and actual == body
    assert headers.get_all(CSP) == [policy.replace(DENY, SELF)]
    assert headers['X-Content-Type-Options'] == 'nosniff'


@pytest.mark.parametrize('status,mime,policies,extra', [
    (200, 'text/html', [], []),
    (200, 'text/html', [BASE], []),
    (200, 'text/html', [BASE + '; frame-ancestors *'], []),
    (200, 'text/html', [DENY + '; FRAME-ANCESTORS *'], []),
    (200, 'text/html', [DENY, BASE], []),
    (200, 'text/html', [DENY + ', ' + BASE], []),
    (200, 'application/json', [DENY], []),
    (302, 'text/html', [DENY], [('Location', PREFIX + '/login')]),
    (500, 'text/html', [DENY], []),
    (200, 'text/html', [DENY], [('X-Frame-Options', 'DENY')]),
])
def test_ambiguous_root_is_unframeable(proxy, gateway, status, mime, policies, extra):
    gateway.reply = (status, [('Content-Type', mime), *[(CSP, p) for p in policies], *extra], b'fixture')
    actual, headers, _ = proxy('/')
    assert status == actual
    output = ', '.join(headers.get_all(CSP, []))
    expected = (', '.join(policies) if policies else "default-src 'none'")
    assert output == (expected + (', ' if policies else '; ') + DENY)
    for key, value in extra:
        assert headers[key] == value


@pytest.mark.parametrize('status,mime,extra,addition', [
    (200, 'text/html; charset=utf-8', [], SELF),
    (200, 'text/html', [('X-Frame-Options', 'DENY')], DENY),
    (200, 'text/html', [(CSP, BASE + '; ' + DENY)], DENY),
    (404, 'text/html', [], DENY),
    (200, 'application/json', [], DENY),
])
def test_login_adds_frame_protection_without_replacing_upstream(proxy, gateway, status, mime, extra, addition):
    gateway.reply = (status, [('Content-Type', mime), ('Cache-Control', 'no-store'), *extra], b'login')
    actual, headers, body = proxy('/login?next=abc')
    assert status == actual and body == b'login'
    assert headers.get_all(CSP) == [value for key, value in extra if key == CSP] + [addition]
    assert headers['Cache-Control'] == 'no-store'
    if ('X-Frame-Options', 'DENY') in extra:
        assert headers['X-Frame-Options'] == 'DENY'


@pytest.mark.parametrize('path,policy', [
    ('/webapp/launch', "script-src 'nonce-FAKE-TEST-nonce'; " + DENY),
    ('/assets/webapp-preview.html', 'sandbox; ' + SELF),
    ('/assets/webapp-guest.html', 'sandbox; ' + SELF),
    ('/login/', DENY), ('/api/auth/me', DENY),
])
def test_other_routes_are_not_rewritten(proxy, gateway, path, policy):
    gateway.reply = (200, [('Content-Type', 'text/html'), (CSP, policy),
                           ('Cache-Control', 'no-store')], b'fixture')
    status, headers, body = proxy(path)
    assert status == 200 and body == b'fixture'
    assert headers.get_all(CSP) == [policy] and headers['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('alias', ['//', '/assets/../', '/%6cogin'])
def test_normalized_alias_does_not_get_document_exception(proxy, gateway, alias):
    assert proxy(alias)[0] == 400
    assert gateway.requests == []
