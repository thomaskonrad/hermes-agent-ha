"""Opt-in stock gateway acceptance, in a fresh Linux network namespace only."""
import argparse
import base64
from contextlib import ExitStack, suppress
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess as sp
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

IP = '192.0.2.10'  # TEST-NET-1 address assigned only on this namespace's lo
PRIMARY = 'lan.webapp.test'
LATE = 'cloud.webapp.test'
INDEX = {'1.0.2': 'c40171c54647f75499c1ea75c72713d609337a57611e83a4a2fe4eedc780aa63',
         '1.0.1': 'c127b5bd9250d2e0073cb0d8be3ad275d0181697f9c79e2b2ddbfbc55ac26fd9'}


def start(stack, argv, env, cwd):
    p = sp.Popen(argv, cwd=cwd, env=env, stdin=sp.DEVNULL, stdout=sp.DEVNULL,
                 stderr=sp.DEVNULL, start_new_session=True)
    def stop():
        with suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(timeout=12)
        except sp.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    stack.callback(stop)
    return p


def gateway(stack, root, source, version, host, public_url):
    home = root/'home'; home.mkdir(mode=0o700)
    runtime = root/'runtime'; runtime.mkdir(mode=0o700)
    policy = root/'managed'; policy.mkdir(mode=0o700)
    pw = secrets.token_urlsafe(32)
    env = dict(PATH=os.environ['PATH'], HOME=str(home), HERMES_HOME=str(home), TMPDIR=str(root),
               XDG_RUNTIME_DIR=str(runtime), HERMES_GATEWAY_LOCK_DIR=str(runtime),
               HERMES_CONFIG_BACKEND='file', HERMES_MANAGED_DIR=str(policy),
               HERMES_DASHBOARD_BASIC_AUTH_USERNAME='hermes', HERMES_DASHBOARD_BASIC_AUTH_PASSWORD=pw,
               HERMES_DASHBOARD_BASIC_AUTH_SECRET=secrets.token_urlsafe(32), PYTHONPATH=str(source),
               HERMES_DISABLE_LAZY_INSTALLS='1', HERMES_DISABLE_TELEMETRY='1', PYTHONDONTWRITEBYTECODE='1')
    (home/'config.yaml').write_text(json.dumps({'webapp':dict(enabled=True, host=host, port=19120,
        **({'public_url':public_url} if public_url else {})), 'dashboard':{'session_token_auth':{'enabled':False}}}))
    code = 'import hermes_cli;from hermes_cli.config import get_project_root;print(hermes_cli.__version__,get_project_root())'
    assert sp.check_output([sys.executable,'-c',code], env=env, cwd=home, text=True).strip()==f'{version} {source}'
    p = start(stack,[sys.executable,'-m','hermes_cli.main','gateway','run','--no-supervise'], env,home)
    for _ in range(500):
        assert p.poll() is None, 'fixture gateway exited'
        try:
            with urlopen(f'http://{host}:19120/api/health',timeout=1) as r:
                gated = json.load(r)['auth_required']; break
        except OSError:
            time.sleep(.25)
    else:
        raise RuntimeError('fixture health timeout')
    print(f'gateway host={host} public_url={"one" if public_url else "unset"} auth_required={gated}',flush=True)
    return p, pw, gated


def proxy(stack, root, host):
    cert = root/'tls.pem'; key = root/'tls.key'
    sp.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj',f'/CN={PRIMARY}',
            '-addext',f'subjectAltName=DNS:{PRIMARY},DNS:{LATE}','-keyout',key,'-out',cert],
           check=True,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    pub = sp.check_output(['openssl','x509','-in',cert,'-noout','-pubkey'])
    der = sp.check_output(['openssl','pkey','-pubin','-outform','DER'],input=pub)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
    conf = root/'nginx.conf'
    conf.write_text(f'''user root root; pid {root}/nginx.pid; error_log /dev/null; events {{}} http {{ access_log off;
client_body_temp_path body; proxy_temp_path proxy; fastcgi_temp_path fastcgi; uwsgi_temp_path uwsgi; scgi_temp_path scgi;
map $http_upgrade $upgrade_connection {{ default upgrade; '' close; }}
server {{ listen 127.0.0.1:18443 ssl; ssl_certificate {cert}; ssl_certificate_key {key};
location / {{proxy_http_version 1.1; proxy_set_header Host $http_host; proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection $upgrade_connection; proxy_pass http://{host}:19120;}}
}}}}''')
    sp.run([shutil.which('nginx'),'-p',str(root),'-c',str(conf),'-t'], check=True)
    p = start(stack,[shutil.which('nginx'),'-p',str(root),'-c',str(conf),'-g','daemon off; master_process off;'],
              dict(os.environ),root)
    for _ in range(100):
        assert p.poll() is None, 'TLS proxy exited'
        try:
            with socket.create_connection(('127.0.0.1',18443), timeout=.5): break
        except OSError:
            time.sleep(.05)
    else: raise RuntimeError('TLS proxy timeout')
    return pin


def browser(stack, driver, label, name, address, tls, pin, password):
    # Each alias first exists for its own new browser. Keep the primary open while testing the late alias.
    b = driver.chromium.launch(executable_path=shutil.which('chromium'),args=['--disable-background-networking',
        '--no-proxy-server', f'--host-resolver-rules=MAP {name} {address}, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
        f'--ignore-certificate-errors-spki-list={pin}'])
    stack.callback(b.close)
    page = b.new_page(); page.set_default_timeout(45000)
    ticket = []; ready = []
    def response(r):
        if r.request.method=='POST' and urlsplit(r.url).path=='/api/webapp/socket-ticket': ticket.append(r.status)
    def socket_open(ws):
        if urlsplit(ws.url).path=='/api/ws':
            def received(raw):
                m = json.loads(raw)
                if m.get('method')=='event' and m.get('params',{}).get('type')=='gateway.ready': ready.append(True)
            ws.on('framereceived',received)
    page.on('response',response); page.on('websocket',socket_open)
    origin = f'https://{name}:18443' if tls else f'http://{name}:19120'
    r = page.goto(origin+'/',wait_until='domcontentloaded'); assert r
    if urlsplit(page.url).netloc != urlsplit(origin).netloc or urlsplit(page.url).scheme != urlsplit(origin).scheme:
        print(f'{label} GET / redirected away from requested origin; login not attempted',flush=True)
        return False,None
    if r.status != 200:
        text = r.text()
        reason = 'Invalid Host header' if 'Invalid Host header' in text else 'other'
        print(f'{label} GET / -> {r.status} ({reason}); no login, ticket or WS',flush=True)
        return False,None
    form = page.locator('form[data-provider="basic"]')
    form.wait_for(); print(f'{label} Basic form visible',flush=True)
    form.locator('[name=username]').fill('hermes'); form.locator('[name=password]').fill(password)
    with page.expect_response(lambda r:r.request.method=='POST' and urlsplit(r.url).path=='/auth/password-login') as signed:
        form.locator('button[type=submit]').click()
    assert signed.value.status==200, f'{label} Basic form POST {signed.value.status}'
    for _ in range(450):
        if ready and 200 in ticket: break
        page.wait_for_timeout(100)
    assert ready and 200 in ticket, f'{label} ticket statuses {ticket}, gateway.ready={bool(ready)}'
    assert page.evaluate('location.origin') == origin, f'{label} renderer changed origin'
    assert owner(page), 'wrong or missing Basic identity'
    print(f'{label} GET / -> login; Basic 200, owner verified, ticket 200, renderer WS gateway.ready',flush=True)
    return True,page


def owner(page):
    return page.evaluate("""async () => {const r=await fetch('/api/auth/me'); if(r.status!==200)return false;
      const j=await r.json();return j.user_id==='hermes' && j.provider==='basic'}""")


def run(root, source, version):
    assert socket.if_nameindex()==[(1,'lo')], 'only run inside an isolated loopback-only network namespace'
    assert hashlib.sha256((source/'apps/desktop/dist-webapp/index.html').read_bytes()).hexdigest()==INDEX[version]
    print('stock runtime',version,flush=True)
    for case in ('no-url-loopback','no-url-gated','single-url-control'):
        stage = root/case; stage.mkdir(mode=0o700)
        with ExitStack() as stack:
            host = IP if case=='no-url-gated' else '127.0.0.1'
            url = f'https://{PRIMARY}:18443' if case=='single-url-control' else None
            proc,password,gated = gateway(stack,stage,source,version,host,url)
            if not gated:
                assert case=='no-url-loopback'; print('private listener: not proxied',flush=True); continue
            pin = proxy(stack,stage,host)
            driver = stack.enter_context(sync_playwright())
            for tls in ((False,True) if case=='no-url-gated' else (True,)):
                results=[]
                with ExitStack() as browsers:
                    for n in (PRIMARY,LATE):
                        result = browser(browsers,driver,case+('/tls/' if tls else '/direct/')+n,n,
                                         '127.0.0.1' if tls else host,tls,pin,password)
                        results.append(result)
                    if results[0][1]: assert owner(results[0][1]), 'primary login lost after late alias'
                    assert proc.poll() is None
                    if case=='single-url-control': assert results[0][0], 'declared origin control failed'
                    if case=='no-url-gated' and tls: accepted=all(ok for ok,_ in results)
    return accepted


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('version',choices=INDEX)
    parser.add_argument('source',type=Path); args=parser.parse_args(); os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='stock-origins-') as name:
        path=os.environ['PATH']; os.environ.clear(); os.environ.update(PATH=path,HOME=name,TMPDIR=name)
        tempfile.tempdir=name
        try: ok=run(Path(name),args.source.resolve(),args.version)
        except Exception as exc:
            sys.exit('HARNESS ERROR: '+(str(exc) if isinstance(exc, AssertionError) else type(exc).__name__))
        sys.exit(0 if ok else 'FAIL zero-URL two-origin acceptance')
