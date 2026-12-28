"""Probe a disposable, token-gated Webapp with the image's native dependencies."""
import json
import ssl
import sys
from http.client import HTTPSConnection

from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect


def probe(host, port, cert, token):
    tls = ssl.create_default_context(cafile=str(cert))
    url = f'wss://{host}:{port}/api/ws'
    auth = {'Authorization': 'Bearer ' + token}

    def request(path, headers=None, method='GET', expected=200):
        conn = HTTPSConnection(host, port, timeout=15, context=tls)
        try:
            conn.request(method, path, headers=headers or {})
            response = conn.getresponse()
            assert response.status == expected, (path, response.status)
            if expected == 200:
                return json.loads(response.read())
        finally:
            conn.close()

    status = request('/api/status')
    assert status['auth_required'] and 'session-token' in status['auth_providers']
    request('/api/auth/me', expected=401)
    request('/api/auth/me', {'Authorization': 'Bearer FAKE-TEST-wrong'}, expected=401)
    assert request('/api/auth/me', auth)['provider'] == 'session-token'
    assert request('/api/auth/me', {'X-Hermes-Session-Token': token})['provider'] == 'session-token'
    ticket = request('/api/webapp/socket-ticket?socket=gateway', auth, 'POST')['ticket']

    def ping(query):
        with connect(url + query, ssl=tls, open_timeout=10, close_timeout=2) as ws:
            ws.send(json.dumps({'jsonrpc': '2.0', 'id': 42, 'method': 'gateway.ping'}))
            for _ in range(20):
                reply = json.loads(ws.recv(timeout=10))
                if reply.get('id') == 42:
                    assert reply['result']['ok']
                    return
            raise AssertionError('No gateway.ping reply')

    ping('?token=' + token)
    ping('?ticket=' + ticket)
    for query in ('', '?token=FAKE-TEST-wrong', '?ticket=' + ticket):
        try:
            ping(query)
        except InvalidStatus as e:
            assert e.response.status_code in (401, 403)
        else:
            raise AssertionError('Gateway accepted an invalid socket credential')
    print('Private HTTPS discovery, REST, token and ticket WebSockets, ping and rejection checks passed')


if __name__ == '__main__':
    probe('mobile.test', 9121, '/fullchain.pem', json.load(sys.stdin)['mobile_token'])
