// Confirm that the live gateway accepts the deployment credential in gated
// mode. A private-launch listener reports "loopback" and must stay private.
async function check(r) {
    try {
        const response = await ngx.fetch('http://127.0.0.1:9120/api/auth/me', {
            headers: {'X-Hermes-Session-Token': r.variables.deployment_token}
        });
        if (response.status === 200 && (await response.json()).provider === 'session-token') {
            r.return(204);
            return;
        }
    } catch (_) { /* unavailable, malformed or oversized: never forward */ }
    r.return(403);
}

export default {check};
