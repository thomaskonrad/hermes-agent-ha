// Confirm that the live gateway accepts the deployment credential in gated
// mode. A private-launch listener reports "loopback" and must stay private.
async function check(r) {
    return verify(r, {'X-Hermes-Session-Token': r.variables.deployment_token}, 403);
}

async function mobile(r) {
    const req = r.variables;
    // Native discovery is public. Hermes itself checks socket tokens and
    // single-use tickets on upgrade. Still require a gated listener for both.
    if (req.mobile_method === 'GET' && (/^\/api\/(status|health)(\?|$)/.test(req.request_uri) ||
            (/^\/api\/ws(\?|$)/.test(req.request_uri) && req.webapp_connection === 'upgrade'))) {
        return check(r);
    }
    // Even on otherwise public REST routes require Hermes to authenticate
    // the client, not the proxy. No cookie fallback or custom token verifier.
    const auth = r.headersIn.Authorization;
    const token = r.headersIn['X-Hermes-Session-Token'];
    if (!auth && !token) { r.return(401); return; }
    return verify(r, auth ? {Authorization: auth} : {'X-Hermes-Session-Token': token}, 401);
}

async function verify(r, headers, refusal) {
    try {
        const response = await ngx.fetch('http://127.0.0.1:9120/api/auth/me', {headers});
        if (response.status === 200 && (await response.json()).provider === 'session-token') {
            r.return(204);
            return;
        }
    } catch (_) { /* unavailable, malformed or oversized: never forward */ }
    r.return(refusal);
}

export default {check, mobile};
