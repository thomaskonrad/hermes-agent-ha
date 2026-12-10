"""Exercise the normally booted candidate; only the outer HA hop is simulated."""

import ipaddress
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests'))
from webapp_socket_probe import PREFIX


def browser_session(origin, password, executable=None):
    host = urlsplit(origin).hostname
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, args=[
            '--disable-background-networking', '--no-proxy-server',
            f'--host-resolver-rules=MAP {host} 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
        ])
        try:
            page = browser.new_page(ignore_https_errors=True)  # Only the disposable TLS origin is reachable.
            page.goto(origin + '/panel')
            frame = page.frames[1]
            frame.locator('form[data-provider="basic"] input[name=password]').wait_for()
            assert frame.url.startswith(origin + PREFIX + '/login'), 'embedded owner sign-in missing'
            def api(path, method='GET', body=None):
                # Same-origin parent remains mounted when the renderer navigates.
                return page.evaluate('''async ([url,method,body]) => {
                  const r = await fetch(url, {method, redirect:'manual', ...(body && {
                    headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
                  return [r.status, await r.json().catch(() => null)];
                }''', [PREFIX + '/' + path, method, body])

            assert api('api/auth/me')[0] == 401, 'anonymous identity not denied'
            assert api('api/webapp/socket-ticket?socket=gateway', 'POST')[0] in (401, 403), 'anonymous ticket'
            login = dict(provider='basic', username='hermes', password='FAKE-TEST-incorrect')
            assert api('auth/password-login', 'POST', login)[0] == 401, 'incorrect password was not denied'
            # First exercise the transport before the full renderer opens its own
            # session, so our probe cannot contend with the renderer for a socket.
            login['password'] = password
            assert api('auth/password-login', 'POST', {**login, 'username': 'owner'})[0] == 401, 'old username accepted'
            assert api('auth/password-login', 'POST', login)[0] == 200, 'owner sign-in failed'
            status, identity = api('api/auth/me')
            assert status == 200 and identity['user_id'] == 'hermes' and identity['provider'] == 'basic', 'wrong identity'
            assert any(c['httpOnly'] and c['path'] == PREFIX for c in page.context.cookies()), 'session cookie scope'
            status, body = api('api/webapp/socket-ticket?socket=gateway', 'POST')
            assert status == 200 and body.get('ticket'), 'ticket issuance failed'
            rpc = page.evaluate('''async ([url, ticket]) => await new Promise(resolve => {
              const ws = new WebSocket(url, ['hermes-gateway-v1', 'hermes-gateway-ticket.' + ticket]);
              const timer = setTimeout(() => { resolve('timeout'); ws.close(); }, 45000);
              ws.onclose = () => { clearTimeout(timer); resolve('closed before RPC result'); };
              ws.onmessage = ({data}) => {
                const msg = JSON.parse(data);
                if (msg.method === 'event' && msg.params?.type === 'gateway.ready') {
                  ws.send(JSON.stringify({jsonrpc:'2.0', id:1, method:'session.list', params:{limit:1}}));
                } else if (msg.id === 1) {
                  clearTimeout(timer);
                  resolve(ws.protocol === 'hermes-gateway-v1' && Array.isArray(msg.result?.sessions) ? 'ok' : 'invalid RPC reply');
                  ws.close(1000);
                }
              };
            })''', [origin.replace('https:', 'wss:') + PREFIX + '/api/ws?native_dial=browser', body['ticket']])
            assert rpc == 'ok', f'ticketed session.list: {rpc}'
            assert api('auth/logout', 'POST')[0] == 0 and api('api/auth/me')[0] == 401, 'logout failed'
            # Independently exercise the shipped form and authenticated renderer.
            form = frame.locator('form[data-provider="basic"]')
            form.locator('input[name=username]').fill('hermes')
            form.locator('input[name=password]').fill(password)
            form.locator('button[type=submit]').click()
            page.wait_for_function("document.querySelector('iframe').contentWindow.__HERMES_UI_SURFACE__ === 'webapp'")
            assert api('api/auth/me')[0] == 200, 'renderer did not sign in'
            assert api('auth/logout', 'POST')[0] == 0 and api('api/auth/me')[0] == 401, 'renderer logout failed'
        finally:
            browser.close()


def check_candidate(address, options, port=8099, executable=None):
    address = ipaddress.IPv4Address(address)
    origin = options['test_origin']
    assert origin == 'https://sidebar-fixture.invalid:18080'
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=sidebar-fixture.invalid', '-keyout', str(root / 'key.pem'),
                        '-out', str(root / 'cert.pem')], check=True, stderr=subprocess.DEVNULL)
        conf = root / 'nginx.conf'
        conf.write_text(f'''
worker_processes 1; pid nginx.pid; error_log /dev/null;
events {{}}
http {{
    access_log off;
    client_body_temp_path body; proxy_temp_path proxy;
    fastcgi_temp_path fastcgi; uwsgi_temp_path uwsgi; scgi_temp_path scgi;
    map $http_upgrade $upgrade_connection {{ default upgrade; '' close; }}
    server {{
        listen 127.0.0.1:18080 ssl;
        ssl_certificate {root}/cert.pem; ssl_certificate_key {root}/key.pem;
        location = /panel {{ default_type text/html; return 200 '<iframe src="{PREFIX}/"></iframe>'; }}
        location {PREFIX}/ {{
            proxy_http_version 1.1; proxy_set_header Host $http_host;
            proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection $upgrade_connection;
            proxy_set_header X-Ingress-Path {PREFIX}; proxy_pass http://{address}:{port}/;
        }}
        location / {{ return 404; }}
    }}
}}''')
        nginx = shutil.which('nginx') or '/usr/sbin/nginx'
        proc = subprocess.Popen([nginx, '-p', name, '-c', str(conf), '-g', 'daemon off; master_process off;'])
        try:
            browser_session(origin, options['owner_password'], executable)
            assert proc.poll() is None, 'fixture nginx exited'
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    print('Embedded login, owner identity, ticketed session.list, renderer and logout: OK')


if __name__ == '__main__':
    try:
        check_candidate(sys.argv[1], json.loads(Path(sys.argv[2]).read_text()))
    except Exception as exc:
        # Never publish response bodies, Playwright call logs, cookies or tickets.
        sys.exit(f'Browser check failed: {exc if isinstance(exc, AssertionError) else type(exc).__name__}')
