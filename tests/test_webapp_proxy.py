"""Exercise the ingress config with stock nginx and an isolated loopback upstream."""

from contextlib import contextmanager
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
import re
import shutil
import socket
import ssl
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
TOKEN = 'FAKE-TEST-deployment'


class GatewayServer(ThreadingHTTPServer):
    identity = (200, b'{"provider":"session-token"}')
    reply: tuple[int, list[tuple[str, str]], bytes] = (200, [], b'fixture')
    requests: list[tuple[str, dict[str, str], bytes]]


class Gateway(BaseHTTPRequestHandler):
    def do_GET(self):
        server = cast(GatewayServer, self.server)
        if self.path == '/api/auth/me' and not self.headers.get('X-Forwarded-Prefix'):
            assert 'Cookie' not in self.headers
            if self.headers.get('X-Hermes-Session-Token') != TOKEN and self.headers.get('Authorization') != 'Bearer ' + TOKEN:
                self.send_error(401)
                return
            status, data = server.identity
            self.send_response(status)
            self.end_headers()
            self.wfile.write(data)
            return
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
def running_proxy(tmp, gateway, *, acl='allow 127.0.0.1;\ndeny all;\n', version=None, mobile_port=None):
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
    (tmp / 'policy').mkdir(exist_ok=True)
    (tmp / 'policy/token.conf').write_text(f'set $deployment_token "{TOKEN}";\n')
    for src in CONF.iterdir():
        if src.suffix not in ('.conf', '.js', '.nginx'):
            continue
        text = src.read_text()
        # Refuse to test if a changed template could open a non-loopback listener
        # or silently point this fixture at the real gateway.
        assert all(line in ('listen 8099 default_server;', 'listen 9121 ssl;') for line in
                   re.findall(r'^\s*(listen\s+[^;]+;)', text, re.M))
        assert all(target == 'http://127.0.0.1:9120' for target in
                   re.findall(r'\bproxy_pass\s+([^;]+);', text))
        config = (text.replace('/etc/hermes-webapp', str(tmp))
                  .replace('/run/hermes-ingress', str(runtime))
                  .replace('listen 8099 ', f'listen 127.0.0.1:{port} ')
                  .replace('listen 9121 ', f'listen 127.0.0.1:{mobile_port} ')
                  .replace('allow 10.0.0.0/8;', 'allow 127.0.0.1;')
                  .replace('127.0.0.1:9120', f'127.0.0.1:{gateway.server_port}'))
        if version:
            config = config.replace('$nginx_version', version)
        (tmp / src.name).write_text(config)
    if mobile_port:
        (tmp / 'policy/mobile.conf').write_text(f'include {tmp}/mobile.nginx;\n')
    cmd = [nginx, '-p', str(tmp), '-c', str(tmp / 'nginx.conf')]
    cmd += ['-g', 'load_module /usr/lib/nginx/modules/ngx_http_js_module.so; daemon off; master_process off;']
    syntax = subprocess.run([*cmd, '-t'], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE)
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
                hdrs = {'Host': HOST, 'X-Ingress-Path': PREFIX, 'X-Forwarded-Proto': 'https',
                        'X-Remote-User-Groups': 'system-admin'} | (headers or {})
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


def test_mobile_tls_is_separate_from_admin_ingress(tmp_path, gateway, monkeypatch):
    policy = tmp_path / 'policy'
    policy.mkdir()
    cert = policy / 'fullchain.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                    '-subj', '/CN=localhost', '-addext', 'subjectAltName=IP:127.0.0.1',
                    '-keyout', policy / 'privkey.pem', '-out', cert], check=True, capture_output=True)
    ctx = ssl.create_default_context(cafile=str(cert))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]

    def get(path, headers=None, source='127.0.0.1'):
        conn = HTTPSConnection('127.0.0.1', port, context=ctx, timeout=3, source_address=(source, 0))
        try:
            conn.request('GET', path, headers=headers or {})
            return conn.getresponse().status
        finally:
            conn.close()

    gateway.requests.clear()
    gateway.reply = (200, [], b'fixture')
    auth = {'Authorization': 'Bearer ' + TOKEN}
    forged = {'X-Ingress-Path': PREFIX, 'X-Remote-User-Groups': 'system-admin',
              'Cookie': 'ignored', 'X-Forwarded-For': '10.0.0.1'}
    with running_proxy(tmp_path, gateway, mobile_port=port) as sidebar:
        assert get('/api/status') == 200
        assert 'X-Hermes-Session-Token' not in gateway.requests[-1][1]
        assert get('/api/status', forged, '127.0.0.2') == 403
        assert get('/api/sessions', forged) == 401
        assert get('/api/sessions', {'Authorization': 'Bearer FAKE-TEST-wrong'}) == 401
        assert get('/api/sessions', auth | forged) == 200
        _, headers, _ = gateway.requests[-1]
        assert headers['Authorization'] == auth['Authorization']
        assert not (set(forged) | {'X-Hermes-Session-Token', 'X-Forwarded-Prefix'}) & headers.keys()
        assert get('/api/sessions', {'X-Hermes-Session-Token': TOKEN}) == 200
        assert get('/api/sessions', auth | {'Origin': 'https://other.invalid'}) == 403
        assert get('/api/webapp/window-ticket', auth) == 403
        assert get('/', auth) == 403
        assert sidebar('/api/sessions', headers={'X-Remote-User-Groups': 'system-users'} | auth)[0] == 403
        assert sidebar('/api/sessions')[0] == 200
        monkeypatch.setattr(gateway, 'identity', (200, b'{"provider":"loopback"}'))
        assert get('/api/sessions', auth) in (401, 403)
        assert get('/api/ws?token=' + TOKEN, {'Upgrade': 'websocket'}) in (401, 403)


def test_transport(tmp_path, gateway):
    gateway.requests.clear()
    gateway.reply = (200, [('Content-Type', 'application/json')], b'fixture')
    with running_proxy(tmp_path, gateway) as proxy:
        assert proxy('/api/auth/me?profile=default')[0] == 200
        assert proxy('/api/auth/me', source='127.0.0.2')[0] == 403
    (path, headers, _), = gateway.requests
    assert path == '/api/auth/me?profile=default'
    assert headers['Host'] == 'hermes.invalid'
    assert headers['X-Forwarded-Prefix'] == PREFIX


@pytest.mark.parametrize('path,method,headers', [
    ('/', 'GET', {'X-Remote-User-Groups': ''}),
    ('/', 'GET', {'X-Remote-User-Groups': 'system-users'}),
    ('/', 'GET', {'X-Remote-User-Groups': 'system-admin-fake'}),
    ('/', 'GET', {'X-Forwarded-Proto': ''}),
    ('/', 'GET', {'X-Forwarded-Proto': 'https,http'}),
    ('/', 'GET', {'Sec-Fetch-Site': 'same-site'}),
    ('/api/webapp/socket-ticket', 'POST', {'Origin': ORIGIN, 'Sec-Fetch-Site': 'cross-site'}),
    ('/api/webapp/socket-ticket', 'POST', {'Origin': ORIGIN, 'X-Forwarded-Proto': 'http'}),
    ('/api/webapp/socket-ticket', 'POST', {'Origin': 'https://panel.example.invalid'}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Origin': ORIGIN, 'X-Remote-User-Groups': ''}),
    ('/api/ws', 'GET', {'Upgrade': 'websocket', 'Origin': ORIGIN, 'Sec-Fetch-Site': 'same-site'}),
    ('/login', 'GET', {'X-Ingress-Path': ''}),
    ('/login', 'GET', {'X-Ingress-Path': '/api/hassio_ingress/a/../b'}),
    ('/login', 'GET', {'X-Ingress-Path': '//foreign.example.invalid/a'}),
    ('/api/auth/me', 'GET', {'Origin': 'https://foreign.example.invalid'}),
    ('/api/webapp/socket-ticket', 'POST', {}),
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


def test_multiple_addresses_on_one_running_proxy(proxy, gateway):
    for scheme, host in [('http', 'homeassistant.local:8123'), ('https', 'cloud.example.invalid'),
                         ('http', '192.168.1.5:8123'), ('https', '[fd00::1]:8443')]:
        headers = {'Host': host, 'X-Forwarded-Proto': scheme, 'X-Remote-User-Groups': 'system-users,system-admin'}
        assert proxy(headers=headers)[0] == 200
        headers['Origin'] = scheme + '://' + host
        assert proxy('/api/webapp/socket-ticket', method='POST', headers=headers)[0] == 200
        assert gateway.requests[-1][1]['Origin'] == headers['Origin']
        assert proxy('/api/ws', headers=headers | {'Upgrade': 'websocket'})[0] == 200
        assert 'X-Hermes-Session-Token' not in gateway.requests[-1][1]


def test_gateway_must_verify_deployment_token_on_each_request(proxy, gateway, monkeypatch):
    assert proxy('/data')[0] == 200
    for identity in [(401, b''), (302, b''), (200, b'{}'), (200, b'bad'), (200, b'{"provider":"loopback"}')]:
        monkeypatch.setattr(gateway, 'identity', identity)
        assert proxy('/data')[0] == 403
        assert proxy('/api/ws', headers={'Upgrade': 'websocket', 'Origin': ORIGIN})[0] == 403
    assert [r[0] for r in gateway.requests] == ['/data']


@pytest.mark.parametrize('path', ['/webapp/launch', '/webapp/window-session', '/api/webapp/window-ticket'])
def test_private_launch_unavailable(proxy, gateway, path):
    assert proxy(path)[0] == 403
    assert not gateway.requests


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


def test_proxy_isolates_credentials(proxy, gateway):
    fake = 'FAKE-TEST-value'
    data = b'{"fixture":true}'
    gateway.reply = (200, [('Set-Cookie', 'secret=FAKE-TEST-value'), ('X-Hermes-Session-Token', TOKEN)], b'fixture')
    status, response_headers, _ = proxy('/api/webapp/socket-ticket', method='POST', body=data, headers={
        'Origin': ORIGIN, 'Cookie': 'fixture=session', 'Content-Type': 'application/json',
        'Sec-Fetch-Site': 'same-origin', 'X-Forwarded-Prefix': '/foreign',
        'X-Forwarded-Host': 'foreign.invalid',
        **dict.fromkeys(['Forwarded', 'X-Forwarded-For', 'X-Remote-User-Id',
                         'X-Hermes-Session-Token', 'Authorization', 'X-Arbitrary-Trust'], fake),
    })
    assert status == 200
    (_, headers, body), = gateway.requests
    assert fake not in headers.values()
    assert headers['Origin'] == ORIGIN and headers['Sec-Fetch-Site'] == 'same-origin'
    assert 'Cookie' not in headers and 'Set-Cookie' not in response_headers
    assert 'X-Hermes-Session-Token' not in response_headers
    assert 'X-Remote-User-Groups' not in headers and 'Authorization' not in headers
    assert headers['X-Hermes-Session-Token'] == TOKEN
    assert headers['Content-Type'] == 'application/json'
    assert headers['X-Forwarded-Prefix'] == PREFIX
    assert headers.get('X-Forwarded-Host') != 'foreign.invalid'
    assert body == data


def test_websocket_upgrade_uses_private_origin_and_browser_ticket(proxy, gateway):
    gateway.reply = (101, [('Connection', 'upgrade'), ('Upgrade', 'websocket')], b'')
    status, _, _ = proxy('/api/ws', headers={
        'Upgrade': 'websocket', 'Connection': 'Upgrade', 'Origin': ORIGIN,
        'Sec-WebSocket-Protocol': 'fixture-protocol', 'Sec-WebSocket-Version': '13',
        'Sec-WebSocket-Key': 'FAKE-TEST-key',
    })
    assert status == 101
    (_, headers, _), = gateway.requests
    assert headers['Origin'] == 'http://' + headers['Host'] == 'http://hermes.invalid'
    assert 'X-Hermes-Session-Token' not in headers
    assert headers['Upgrade'].lower() == 'websocket' and headers['Connection'].lower() == 'upgrade'
    assert headers['Sec-WebSocket-Protocol'] == 'fixture-protocol'
    assert headers['Sec-WebSocket-Version'] == '13' and headers['Sec-WebSocket-Key'] == 'FAKE-TEST-key'


BASE = "default-src 'none'; script-src 'sha256-FAKE-TEST-hash'"


@pytest.mark.parametrize('policy', [BASE + '; ' + DENY, DENY + '; ' + BASE,
                                    BASE + '; ' + DENY + "; worker-src 'none'"])
def test_root_offsets_and_frame_policy_leave_bootstrap_intact(proxy, gateway, policy):
    body = b'<html><head><script>fixture()</script></head><body><div id="root"></div></body></html>'
    gateway.reply = (200, [('Content-Type', 'text/html; charset=utf-8'), (CSP, policy),
                           ('X-Content-Type-Options', 'nosniff')], body)
    status, headers, actual = proxy('/?profile=default')
    style = b'<style>html[data-portal-safe-area] #root:not([data-browser-viewport]){top:0!important}</style>'
    assert status == 200
    assert actual == body.replace(b'</head>', style + b'</head>')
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


@pytest.mark.parametrize('path,policy', [
    ('/login', DENY),
    ('/assets/webapp-preview.html', 'sandbox; ' + SELF),
    ('/assets/webapp-guest.html', 'sandbox; ' + SELF),
    ('/login/', DENY), ('/api/auth/me', DENY),
])
def test_other_routes_are_not_rewritten(proxy, gateway, path, policy):
    document = b'<html><head></head><body>fixture</body></html>'
    gateway.reply = (200, [('Content-Type', 'text/html'), (CSP, policy),
                           ('Cache-Control', 'no-store')], document)
    status, headers, body = proxy(path)
    assert status == 200 and body == document
    assert headers.get_all(CSP) == [policy] and headers['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('alias', ['//', '/assets/../', '/%2f'])
def test_normalized_alias_does_not_get_document_exception(proxy, gateway, alias):
    assert proxy(alias)[0] == 400
    assert gateway.requests == []
