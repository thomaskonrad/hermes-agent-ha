"""Run only on the disposable VM launched by run.sh; output fixed labels, not logs."""
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import requests
from playwright.sync_api import sync_playwright

PRIMARY = 'http://localhost:18123'
LATE = 'http://ha-late.test:18123'
STORE = 'https://github.com/thomaskonrad/hermes-agent-ha#verify-haos-ingress'
CANARY = 'haos_ingress_canary'
PREVIEW = 'hermes_agent_webapp_test'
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


def login(browser, origin, password):
    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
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


def supervisor(page, path, method='get', data=None):
    msg = {'type': 'supervisor/api', 'endpoint': path, 'method': method, 'timeout': None}
    if data is not None:
        msg['data'] = data
    ok, result = page.evaluate('''async msg => {
      try { return [true, await document.querySelector('home-assistant').hass.callWS(msg) ?? null]; }
      catch (e) { return [false, Number.isInteger(e?.status_code) ? e.status_code : 0]; }
    }''', msg)
    if not ok:
        print('Supervisor request failed; numeric status:', result)
        raise ApiError
    return result


def install(page, slug):
    supervisor(page, f'/addons/{slug}/install', 'post')
    info = supervisor(page, f'/addons/{slug}/info')
    assert info['slug'] == slug and info['ingress'] and info['protected']
    if slug.endswith('_' + PREVIEW):
        assert info['version'] == '1.0.1-beta.1'
        print('PASS: Supervisor installed webapp-test 1.0.1-beta.1')
    # This is HA's ordinary Show in sidebar switch, not an app setting.
    supervisor(page, f'/addons/{slug}/options', 'post', {'ingress_panel': True})
    assert supervisor(page, f'/addons/{slug}/info')['ingress_panel']
    print('PASS: Supervisor installed app, protection on, sidebar enabled')


def sidebar(page, slug):
    page.locator(f'a[href="/{slug}"]').first.click(timeout=45000)
    page.wait_for_function('slug => location.pathname.split("/")[1] === slug', arg=slug)


def marker(page, slug):
    sidebar(page, slug)
    page.frame_locator('iframe').locator('#haos-canary').wait_for(timeout=45000)
    assert any(urlsplit(f.url).path.startswith('/api/hassio_ingress/') for f in page.frames)
    print('PASS: actual sidebar and authenticated ingress iframe rendered canary')


def preview(page, slug):
    sidebar(page, slug)
    for _ in range(40):
        for frame in page.frames:
            if not urlsplit(frame.url).path.startswith('/api/hassio_ingress/'):
                continue
            if frame.locator('input[type=password]:visible').count():
                return 'second sign-in shown'
            if (frame.locator('textarea:visible,[contenteditable=true]:visible').count()
                    and frame.evaluate("window.__HERMES_UI_SURFACE__ === 'webapp'")):
                return 'composer visible'
        page.wait_for_timeout(500)
    return 'no embedded chat composer'


def main():
    assert os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted'
    password = secrets.token_urlsafe(32)
    checkpoint('HA onboarding')
    onboard(password)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which('google-chrome'), args=['--no-proxy-server'])
        checkpoint('primary HA browser login')
        first = login(browser, PRIMARY, password)
        checkpoint('load isolated Supervisor repository')
        supervisor(first, '/store/repositories', 'post', {'repository': STORE})
        apps = supervisor(first, '/store')['addons']
        canary, app = [next(a['slug'] for a in apps if a['slug'].endswith('_' + name)) for name in (CANARY, PREVIEW)]
        checkpoint('canary install and start')
        install(first, canary)
        supervisor(first, f'/addons/{canary}/start', 'post')
        checkpoint('primary canary sidebar')
        marker(first, canary)
        checkpoint('actual unchanged preview install')
        failure = None
        try:
            install(first, app)
            checkpoint('actual unchanged preview start with shipped defaults')
            info = supervisor(first, f'/addons/{app}/info')
            assert info['options'] == {'owner_password': '', 'test_origin': ''}
            supervisor(first, f'/addons/{app}/start', 'post')
        except ApiError:
            failure = stage + ' refused by Supervisor'
        else:
            time.sleep(8)
            state = supervisor(first, f'/addons/{app}/info')['state']
            if state != 'started':
                failure = 'preview did not remain started (' + (state if state in ('error','stopped','unknown','startup') else 'other') + ')'
        if failure:
            print('FAIL:', failure)
        checkpoint('introduce second local hostname after start attempt')
        subprocess.run(['sudo', 'tee', '-a', '/etc/hosts'], input='\n127.0.0.1 ha-late.test\n', text=True,
                       stdout=subprocess.DEVNULL, check=True)
        assert socket.gethostbyname('ha-late.test') == '127.0.0.1'
        second = login(browser, LATE, password)
        marker(second, canary)
        if failure:
            # Still exercise the sidebar if Supervisor installed and exposed it.
            if first.locator(f'a[href="/{app}"]').count():
                for name, page in [('primary', first), ('late', second)]:
                    checkpoint(name + ' HA admin opens preview')
                    print(name, preview(page, app))
            return 1
        results = []
        for name, page in [('primary', first), ('late', second)]:
            checkpoint(name + ' HA admin opens preview')
            result = preview(page, app)
            print(name, result)
            results.append(result)
        return int(results != ['composer visible', 'composer visible'])


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        # Never expose credentials, Playwright call logs, URLs, response bodies, or guest logs.
        print('BLOCK:', stage, type(exc).__name__)
        sys.exit(1)