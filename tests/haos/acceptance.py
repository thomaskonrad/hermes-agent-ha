"""Run only on the disposable VM launched by run.sh; output fixed labels, not logs."""
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import requests
from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright
from websockets.sync.client import connect
from jobs import result as job_result

PRIMARY = 'http://localhost:18123'
LATE = 'http://ha-late.test:18123'
STORE = 'https://github.com/thomaskonrad/hermes-agent-ha#verify-haos-delegation-stage'
CANARY = 'haos_ingress_canary'
PREVIEW = 'hermes_delegation_verify'
VERSION = '1.0.1-verify.1'
stage = 'preflight'


def checkpoint(name):
    global stage
    stage = name
    print('CHECK:', name, flush=True)


def onboard(password):
    client = requests.Session()
    client.trust_env = False
    def post(path, **kw):
        r = client.post(PRIMARY + path, timeout=60, allow_redirects=False, **kw)
        r.raise_for_status()
        return r.json()

    client_id = PRIMARY + '/'
    code = post('/api/onboarding/users', json={'name': 'Acceptance Admin', 'username': 'acceptance',
                'password': password, 'client_id': client_id, 'language': 'en'})['auth_code']
    token = post('/auth/token', data={'grant_type': 'authorization_code', 'code': code,
                                      'client_id': client_id})['access_token']
    client.headers['Authorization'] = 'Bearer ' + token
    post('/api/onboarding/core_config', json={})
    post('/api/onboarding/analytics', json={})
    post('/api/onboarding/integration', json={'client_id': client_id, 'redirect_uri': PRIMARY + '/?auth_callback=1'})
    print('PASS: ephemeral HA owner created through fresh onboarding')
    return token


def login(browser, origin, password):
    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
    def record(response):
        if response.request.resource_type == 'document' and urlsplit(response.url).path.startswith('/api/hassio_ingress/'):
            labels = {200: 'UI: ingress-document-ok', 401: 'UI: ingress-unauthorized', 403: 'UI: ingress-forbidden',
                      404: 'UI: ingress-not-found', 502: 'UI: ingress-bad-gateway'}
            print(labels.get(response.status, 'UI: ingress-document-other'))
    page.on('response', record)
    page.goto(origin)
    user = page.locator('ha-auth-flow input:not([type=password]):not([type=checkbox]):visible').first
    user.wait_for(timeout=60000)
    assert page.url.startswith(origin + '/auth/authorize')
    user.fill('acceptance')
    pw = page.locator('ha-auth-flow input[type=password]')
    pw.fill(password)
    pw.press('Enter')
    page.wait_for_function("document.querySelector('home-assistant')?.hass?.user?.is_admin === true", timeout=60000)
    print('PASS: genuine HA frontend signed in as administrator')
    return page


class ApiError(Exception):
    pass


class Management:
    """Use the same Core admin WS API, independent of frontend reloads."""

    def __init__(self, ws, token):
        self.ws = ws
        self.seq = 0
        assert self.receive()['type'] == 'auth_required'
        self.ws.send(json.dumps({'type': 'auth', 'access_token': token}))
        assert self.receive()['type'] == 'auth_ok'

    def receive(self):
        return json.loads(self.ws.recv(timeout=900))

    def __call__(self, path, method='get', data=None):
        self.seq += 1
        msg = {'id': self.seq, 'type': 'supervisor/api', 'endpoint': path,
               'method': method, 'timeout': 850}
        if data is not None:
            msg['data'] = data
        self.ws.send(json.dumps(msg))
        reply = self.receive()
        assert reply['type'] == 'result' and reply['id'] == self.seq
        if not reply['success']:
            # Never print a server-supplied error or any part of an ingress URL.
            detail = str(reply.get('error', '')).lower()
            for marker, label in (('no space left', 'storage-full'), ('not enough free space', 'storage-low'),
                                  ('timeout', 'request-timeout'), ('timed out', 'request-timeout'),
                                  ('build', 'build-error'), ('docker', 'container-error'),
                                  ('unauthorized', 'authorization-error'), ('unhealthy', 'unhealthy-system')):
                if marker in detail:
                    print('API:', label)
                    break
            raise ApiError
        return reply['result']


def background_install(api, slug):
    start = api(f'/store/addons/{slug}/install', 'post', {'background': True})
    if not start:
        return  # Already finished; still verify installed info below.
    job_id = start['job_id']
    assert re.fullmatch(r'[a-fA-F0-9-]{32,36}', job_id)
    print('JOB: Supervisor accepted background install')
    deadline = time.monotonic() + 32 * 60
    disk_size = os.stat('disk.qcow2').st_blocks
    while time.monotonic() < deadline:
        try:
            info = api(f'/jobs/{job_id}')
        except ApiError:
            # Completed jobs can disappear. A failed GET is not an install refusal.
            print('JOB: job lookup unavailable; verifying installed state')
            verify = api(f'/store/addons/{slug}/info')
            if verify['installed'] and verify['version'] == VERSION:
                print('JOB: exact installed version confirmed after job lookup')
                return
            print('JOB: preview not installed after job lookup')
            raise LookupError from None
        outcome = job_result(info)
        if outcome == 'completed':
            print('JOB: Supervisor completed background install')
            return
        if outcome == 'failed':
            print('JOB: Supervisor recorded install error')
            raise ApiError
        size = os.stat('disk.qcow2').st_blocks
        print('JOB: running disk growing' if size > disk_size else 'JOB: running disk not growing')
        disk_size = size
        if shutil.disk_usage('.').free < 2 * 1024**3:
            print('BLOCK: runner storage low')
            raise RuntimeError
        time.sleep(30)
    print('BLOCK: Supervisor install still running at deadline')
    raise TimeoutError


def build_diagnostic(page):
    # Normal admin log view, reduced inside Chromium; never expose text or URLs.
    codes = page.evaluate("""async () => {
      const hass = document.querySelector('home-assistant')?.hass;
      if (!hass) return [];
      const r = await hass.fetchWithAuth('/api/hassio/supervisor/logs');
      if (!r.ok) return [];
      const text = (await r.text()).toLowerCase();
      return ['no space left on device','error building','failed to build','failed to solve','unauthorized',
              'too many requests','temporary failure resolving','i/o timeout','unexpected eof',
              'out of memory','exit code: 100','job does not exist','successfully built'].map(v => text.includes(v));
    }""")
    labels = ('storage-full', 'build-error', 'builder-failed', 'build-solve-failed', 'authorization-error',
              'registry-rate-limit', 'dns-failure', 'network-timeout', 'unexpected-eof', 'out-of-memory',
              'package-command-error', 'job-expired', 'build-success-marker')
    for label, present in zip(labels, codes):
        if present:
            print('SUPERVISOR:', label)


def install(api, slug):
    label = 'preview' if slug.endswith('_' + PREVIEW) else 'canary'
    checkpoint(label + ' Supervisor install')
    if label == 'preview':
        background_install(api, slug)
    else:
        api(f'/addons/{slug}/install', 'post')
    checkpoint(label + ' installed app info')
    info = api(f'/addons/{slug}/info')
    assert info['slug'] == slug and info['ingress'] and info['protected']
    if label == 'preview':
        assert info['version'] == VERSION
        print('PASS: Supervisor installed isolated verification build')
    checkpoint(label + ' enable sidebar')
    # This is HA's ordinary Show in sidebar switch, not an app setting.
    api(f'/addons/{slug}/options', 'post', {'ingress_panel': True})
    assert api(f'/addons/{slug}/info')['ingress_panel']
    print('PASS: Supervisor installed app, protection on, sidebar enabled')


def sidebar(page, slug):
    # A newly registered panel may not be in an already-open frontend's panel list.
    origin = urlsplit(page.url)
    base = f'{origin.scheme}://{origin.netloc}'
    assert base in (PRIMARY, LATE, 'http://127.0.0.1:18123')
    page.goto(base + '/', wait_until='domcontentloaded')
    page.wait_for_function("document.querySelector('home-assistant')?.hass?.user?.is_admin === true", timeout=60000)
    registered = page.evaluate("slug => !!document.querySelector('home-assistant').hass.panels?.[slug]", slug)
    print('UI: panel-registered' if registered else 'UI: panel-not-yet-registered')
    control = page.locator(f'#sidebar-panel-{slug}, a[href="/{slug}"]').first
    try:
        control.click(timeout=20000)
        page.wait_for_function('slug => location.pathname.split("/")[1] === slug', arg=slug)
        print('UI: sidebar-click')
        return True
    except BrowserTimeout:
        print('UI: sidebar-click-unavailable')
        # Diagnostic only, still the ordinary HA route and HA-authenticated iframe.
        # Never construct an ingress URL or manufacture an ingress session.
        page.goto(base + '/' + slug, wait_until='domcontentloaded')
        return False


def marker(page, slug):
    clicked = sidebar(page, slug)
    until = time.monotonic() + 50
    while time.monotonic() < until:
        for frame in page.frames:
            if urlsplit(frame.url).path.startswith('/api/hassio_ingress/'):
                if frame.locator('#haos-canary').count():
                    print('PASS: authenticated ingress iframe rendered canary')
                    return True, clicked
        page.wait_for_timeout(500)
    print('UI: canary-frame-without-marker' if any(urlsplit(f.url).path.startswith('/api/hassio_ingress/')
          for f in page.frames) else 'UI: canary-frame-absent')
    return False, clicked


def locked_panel(page, slug):
    assert sidebar(page, slug), 'must use sidebar'
    until = time.monotonic() + 50
    while time.monotonic() < until:
        for frame in page.frames:
            if not urlsplit(frame.url).path.startswith('/api/hassio_ingress/'):
                continue
            if not frame.locator('#hermes-delegation-pending').is_visible():
                continue
            assert not frame.locator('input,textarea,[contenteditable=true]').count()
            # Use the browser's real cookie jar and iframe URL, not a constructed HA session.
            # Check our denial marker too: a refusal by some other hop is not this test.
            prefix = frame.url.partition('?')[0]
            assert prefix.endswith('/')
            for path, method in [('api/auth/me', 'GET'), ('webapp/launch', 'GET'),
                                 ('api/webapp/socket-ticket?socket=gateway', 'POST'), ('api/ws', 'GET')]:
                res = page.request.fetch(prefix + path, method=method, max_redirects=0)
                assert res.status == 403 and res.headers.get('x-hermes-state') == 'delegation-pending'
                assert 'set-cookie' not in res.headers
                res.dispose()
            print('PASS: HA-authorized locked panel; identity, launch, ticket and WS path denied; no Hermes cookie')
            return
        page.wait_for_timeout(500)
    raise AssertionError('locked status not visible')


def main():
    assert os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted'
    password = secrets.token_urlsafe(32)
    checkpoint('HA onboarding')
    token = onboard(password)
    with connect('ws://127.0.0.1:18123/api/websocket', proxy=None, max_size=8 * 1024**2) as ws, sync_playwright() as pw:
        api = Management(ws, token)
        del token
        browser = pw.chromium.launch(executable_path=shutil.which('google-chrome'), args=['--no-proxy-server'])
        checkpoint('primary HA browser login')
        first = login(browser, PRIMARY, password)
        checkpoint('load isolated Supervisor repository')
        api('/store/repositories', 'post', {'repository': STORE})
        apps = api('/store')['addons']
        canary, app = [next(a['slug'] for a in apps if a['slug'].endswith('_' + name)) for name in (CANARY, PREVIEW)]
        listing = api(f'/store/addons/{app}/info')
        assert listing.get('version_latest') == VERSION or listing.get('version') == VERSION
        print('PASS: Supervisor store offers the isolated verification build')
        checkpoint('canary install and start')
        install(api, canary)
        checkpoint('canary Supervisor start')
        api(f'/addons/{canary}/start', 'post')
        checkpoint('primary canary sidebar')
        primary_marker = marker(first, canary)
        checkpoint('second canary baseline on separate HA origin')
        alternate = login(browser, 'http://127.0.0.1:18123', password)
        alt_marker = marker(alternate, canary)
        if primary_marker[0] and alt_marker[0]:
            print('PASS: authenticated canary iframe on two distinct origins')
        if not primary_marker[0]:
            checkpoint('repeat primary sidebar after canary warmup')
            primary_marker = marker(first, canary)
        baseline = all(primary_marker + alt_marker)
        if baseline:
            print('PASS: authenticated canary sidebar on two distinct origins')
        else:
            print('FAIL: canary sidebar baseline incomplete')
        checkpoint('candidate install')
        try:
            install(api, app)
        except (ApiError, LookupError):
            build_diagnostic(first)
            raise
        checkpoint('candidate start with untouched defaults')
        info = api(f'/addons/{app}/info')
        assert info['options'] == {'owner_password': '', 'test_origin': ''}
        try:
            api(f'/addons/{app}/start', 'post')
            time.sleep(8)
            assert api(f'/addons/{app}/info')['state'] == 'started'
        except (ApiError, AssertionError):
            # Classify only fixed bootstrap failures inside the already-authenticated browser.
            codes = first.evaluate("""async slug => {
              const r = await document.querySelector('home-assistant').hass.fetchWithAuth('/api/hassio/addons/' + slug + '/logs');
              const text = r.ok ? await r.text() : '';
              return ['Webapp test not started:', '[ingress-access] refused:', '[emerg]', 'Permission denied'].map(x => text.includes(x));
            }""", app)
            for label, present in zip(('options', 'supervisor-source', 'nginx', 'permission'), codes):
                if present:
                    print('BOOT:', label)
            raise
        checkpoint('primary HA admin opens candidate')
        locked_panel(first, app)
        checkpoint('introduce second local hostname after start attempt')
        subprocess.run(['sudo', 'tee', '-a', '/etc/hosts'], input='\n127.0.0.1 ha-late.test\n', text=True,
                       stdout=subprocess.DEVNULL, check=True)
        assert socket.gethostbyname('ha-late.test') == '127.0.0.1'
        second = login(browser, LATE, password)
        late_marker = marker(second, canary)
        checkpoint('late HA admin opens the same running candidate')
        locked_panel(second, app)
        info = api(f'/addons/{app}/info')
        assert info['state'] == 'started' and info['options'] == {'owner_password': '', 'test_origin': ''}
        print('BOUNDARY: no origin-bound delegation, no native session, no dashboard or chat')
        return int(not baseline or not all(late_marker))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        # Never expose credentials, Playwright call logs, URLs, response bodies, or guest logs.
        print('BLOCK:', stage, type(exc).__name__)
        sys.exit(1)
