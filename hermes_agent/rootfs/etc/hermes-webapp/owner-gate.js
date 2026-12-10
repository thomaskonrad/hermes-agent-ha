// No cookies, credentials, forwarded headers, or client-selected destination.
const backend = 'http://127.0.0.1:9120';

async function check(r) {
    try {
        const login = await ngx.fetch(backend + '/auth/login?provider=basic', {headers: {Host: r.headersIn.Host}});
        const auth = await ngx.fetch(backend + '/api/auth/providers');
        // A private-launch gateway refuses browser login. A different public
        // host redirects to that host; only the declared one redirects to /login.
        if (login.status === 302 && login.headers.get('Location') === '/login' && auth.status === 200) {
            const providers = (await auth.json()).providers;
            if (Array.isArray(providers) && providers.length === 1 &&
                providers[0].name === 'basic' && providers[0].supports_password === true) {
                r.return(204);
                return;
            }
        }
    } catch (_) { /* unavailable, malformed or oversized: never forward */ }
    r.return(403);
}

export default {check};