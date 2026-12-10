"""Disposable Linux component test for the browser-hosted Desktop gateway socket.

Run `python tests/webapp_socket_probe.py` in the pinned Hermes Python environment
with `playwright` installed and `chromium` and `nginx` on PATH. No HA connection,
existing browser, stored credential, or upstream edit is needed. The public URL
is the single declared fixture origin, not a way to trust arbitrary HA origins.
"""

import asyncio
from contextlib import AsyncExitStack
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sys
import tempfile
from types import SimpleNamespace


PREFIX = '/api/hassio_ingress/disposable-test'
HOST = 'sidebar-fixture.invalid'
PIN = Path(__file__).resolve().parents[1] / 'hermes_agent' / 'Dockerfile'

# apps/desktop/src/lib/browser-transport.ts (ticketedWebsocketUrl) and
# apps/desktop/src/api/canonical-protocol.ts (openGatewaySocket).
DIAL = """async ({base, id, ticket}) => {
  const url = new URL(base + '/api/ws?native_dial=browser', location.origin);
  url.protocol = 'ws:';
  return await new Promise(resolve => {
    const ws = new WebSocket(url, ['hermes-gateway-v1', 'hermes-gateway-ticket.' + ticket]);
    let result = 'closed before reply';
    const timer = setTimeout(() => { ws.close(); resolve('timeout'); }, 15000);
    ws.onmessage = ({data}) => {
      const msg = JSON.parse(data);
      if (msg.method === 'event' && msg.params?.type === 'gateway.ready') {
        if (ws.protocol !== 'hermes-gateway-v1') { result = 'wrong protocol'; ws.close(); return; }
        ws.send(JSON.stringify({jsonrpc:'2.0', id, method:'session.list', params:{limit:1}}));
      } else if (msg.id === id) {
        result = msg.jsonrpc === '2.0' && Array.isArray(msg.result?.sessions)
          && msg.result.sessions.length === 0 ? 'ok' : 'unexpected RPC reply';
        ws.close(1000);
      }
    };
    ws.onclose = () => { clearTimeout(timer); resolve(result); };
  });
}"""


class ProbeFailure(Exception):
    """Only fixed labels and numeric statuses may be reported."""


def require(condition, label):
    if not condition:
        raise ProbeFailure(label)


async def run(root, report):
    import hermes_cli
    from gateway.run_api import start_gateway_api, stop_gateway_api
    from gateway.webapp_listener import WebappMount
    from hermes_cli.config import get_project_root
    from hermes_cli.dashboard_auth.registry import register_provider
    from hermes_cli.webapp import webapp_dist_dir
    from playwright.async_api import async_playwright  # ty: ignore[unresolved-import] -- opt-in dependency
    from plugins.dashboard_auth.basic import BasicAuthProvider, _settings

    pin = re.search(r'^FROM nousresearch/hermes-agent:v([\d.]+)-desktop@', PIN.read_text(), re.M)
    require(pin and pin[1] == hermes_cli.__version__, 'Python runtime differs from Dockerfile release')
    dist = webapp_dist_dir(get_project_root())
    require((dist / 'index.html').is_file(), 'built Desktop bundle missing')
    chromium, nginx = shutil.which('chromium'), shutil.which('nginx')
    if not chromium or not nginx:
        raise ProbeFailure('chromium or nginx missing')
    password = secrets.token_urlsafe(32)
    user = 'fixture-owner'
    os.environ.update(HERMES_DASHBOARD_BASIC_AUTH_USERNAME=user,
                      HERMES_DASHBOARD_BASIC_AUTH_PASSWORD=password,
                      HERMES_DASHBOARD_BASIC_AUTH_SECRET=secrets.token_urlsafe(48))
    register_provider(BasicAuthProvider(**_settings()))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    origin = f'http://{HOST}:{port}'
    async with AsyncExitStack() as stack:
        svc = await start_gateway_api(SimpleNamespace(), webapp=WebappMount(dist, root / 'hermes', origin))
        stack.push_async_callback(stop_gateway_api, svc)
        # Do not set Origin. Chromium supplies it; log only whether it matched.
        conf = root / 'nginx.conf'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            ingress_port = sock.getsockname()[1]
        templates = PIN.parent / 'rootfs/etc/hermes-webapp'
        (root / 'supervisor-access.conf').write_text('allow 127.0.0.1;\ndeny all;\n')
        (root / 'webapp-origins.map').write_text(f'"{HOST}:{port}" "{origin}";\n')
        candidate = (templates / 'nginx.conf').read_text().replace('/etc/hermes-webapp', str(templates)).replace('/run/hermes-ingress', str(root)).replace('listen 8099 ', f'listen 127.0.0.1:{ingress_port} ').replace('127.0.0.1:9120', svc.api_origin.split('://')[1])
        (root / 'request-maps.conf').write_text((templates / 'request-maps.conf').read_text().replace('/run/hermes-ingress', str(root)))
        candidate = candidate.replace(str(templates / 'request-maps.conf'), str(root / 'request-maps.conf'))
        outer = f'''
  map $http_origin $origin_ok {{ default 0; "{origin}" 1; }}
  map $uri $is_ws {{ default 0; "{PREFIX}/api/ws" 1; }}
  log_format outcome '$status $upstream_status $origin_ok';
  client_body_temp_path body; proxy_temp_path proxy;
  server {{ listen 127.0.0.1:{port}; server_name {HOST};
    access_log socket.status outcome if=$is_ws;
    location = /panel {{ default_type text/html; return 200 '<iframe src="{PREFIX}/"></iframe>'; }}
    location {PREFIX}/ {{
      proxy_http_version 1.1; proxy_set_header Host $http_host;
      proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection upgrade;
      proxy_set_header X-Ingress-Path {PREFIX}; proxy_pass http://127.0.0.1:{ingress_port}/;
    }}
  }}
'''
        conf.write_text(candidate.replace('http {', 'http {\n' + outer, 1))
        proxy = await asyncio.create_subprocess_exec(nginx, '-p', str(root), '-c', str(conf), '-g', 'daemon off; master_process off;')

        async def stop_proxy():
            if proxy.returncode is None:
                proxy.terminate()
            await proxy.wait()

        stack.push_async_callback(stop_proxy)
        pw = await stack.enter_async_context(async_playwright())
        browser = await pw.chromium.launch(executable_path=chromium, args=[
            '--disable-background-networking', '--no-proxy-server',
            f'--host-resolver-rules=MAP {HOST} 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
        ])
        stack.push_async_callback(browser.close)
        page = await browser.new_page()
        require(proxy.returncode is None, 'fixture proxy failed to bind')
        await page.goto(origin + '/panel')
        frame = page.frames[1]
        require(frame.url.startswith(origin + PREFIX + '/login'), 'embedded login page')

        async def api(path, method='GET', body=None):
            return await frame.evaluate('''async ({path, method, body}) => {
              const r = await fetch(path, { method, redirect: 'manual', ...(body && {
                headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)}) });
              return [r.status, await r.json().catch(() => null)];
            }''', dict(path=PREFIX + '/' + path, method=method, body=body))

        require((await api('api/auth/me'))[0] == 401, 'anonymous identity not denied')
        status, _ = await api('auth/password-login', 'POST', dict(provider='basic', username=user, password=password))
        require(status == 200, f'password login HTTP {status}')
        try:
            status, identity = await api('api/auth/me')
            require(status == 200 and identity.get('user_id') == user and identity.get('provider') == 'basic',
                    'incorrect owner identity')
            cookies = await page.context.cookies()
            require(any(c['httpOnly'] and c['path'] == PREFIX for c in cookies), 'prefix-scoped session cookie missing')
            report('Owner login and prefix-scoped cookie: OK')
            previous = None
            for attempt in (1, 2):
                status, body = await api('api/webapp/socket-ticket?socket=gateway', 'POST')
                require(status == 200 and body and body.get('ticket'), f'dial {attempt}: ticket HTTP {status}')
                ticket = body['ticket']
                require(ticket != previous, 'ticket not fresh')
                previous = ticket
                result = await frame.evaluate(DIAL, dict(base=PREFIX, id=attempt, ticket=ticket))
                if result != 'ok':
                    lines = (root / 'socket.status').read_text().splitlines()
                    safe = lines[-1] if lines and re.fullmatch(r'\d{3} \d{3} [01]', lines[-1]) else 'unavailable'
                    raise ProbeFailure(f'dial {attempt}: {result}; proxy/upstream status and Origin match: {safe}')
                report(f'Dial {attempt}: gateway.ready and authenticated session.list reply OK')
            await frame.goto(origin + PREFIX + '/', wait_until='domcontentloaded')
            require(await frame.evaluate('window.__HERMES_UI_SURFACE__') == 'webapp', 'embedded renderer did not bootstrap')
            report('Embedded renderer bootstrap behind candidate proxy: OK')
        finally:
            status, _ = await api('auth/logout', 'POST')
            # The browser returns opaque status 0 for the manual redirect to /login.
            require(status == 0 and (await api('api/auth/me'))[0] == 401, 'logout not verified')
            report('Logout: identity denied (401)')
        require((root / 'socket.status').read_text().splitlines().count('101 101 1') >= 2,
                'two upstream 101 upgrades with the real browser Origin not observed')
        report('Both upgrades: upstream HTTP 101, exact public browser Origin')


def main():
    # Isolate all upstream imports, browser profiles, temp files and provider state.
    # Only explicit progress is emitted; upstream errors may contain private paths.
    path = os.environ.get('PATH', os.defpath)
    with tempfile.TemporaryDirectory(prefix='webapp-socket-') as name, os.fdopen(os.dup(1), 'w') as out:
        root = Path(name).resolve()
        os.chdir(root)
        os.umask(0o077)
        sys.dont_write_bytecode = True
        os.environ.clear()
        os.environ.update(HOME=str(root), HERMES_HOME=str(root / 'hermes'), PATH=path,
                          TMPDIR=str(root), PYTHONDONTWRITEBYTECODE='1')
        tempfile.tempdir = str(root)
        (root / 'hermes').mkdir()
        with open(os.devnull, 'w') as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
        def report(text):
            print(text, file=out, flush=True)
        try:
            asyncio.run(asyncio.wait_for(run(root, report), timeout=80))
        except ProbeFailure as exc:
            report(f'FAIL: {exc}')
            return 1
        except Exception as exc:
            report(f'FAIL: {type(exc).__name__}')
            return 1
        finally:
            os.chdir(root.parent)
        return 0


if __name__ == '__main__':
    sys.exit(main())
