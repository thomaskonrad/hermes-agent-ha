# Stock Webapp: two browser names with no declared URL

This verification branch contains a standalone **positive** acceptance test, not an installable fix. It starts the unmodified gateway CLI and the release's original Desktop Webapp, not the classic dashboard. The desired result is two independently authenticated browsers on their own names while the same gateway stays up. `FAIL zero-URL two-origin acceptance` means that requirement was not met. A harness error is a different result.

## Reproduce

Use a disposable native Linux environment with a compatible Hermes dependency environment, Python 3.14, Chromium, Playwright, nginx, OpenSSL, iproute2 and unprivileged user/network namespaces. The browser package is a test dependency, not an app dependency. The test refuses to run on a network with interfaces other than loopback. Do not point it at Home Assistant or an existing gateway. It makes no real account, cloud, or model requests. Run with Python assertions enabled.

Prepare `SOURCE` as an absolute path to the release's `/opt/hermes` tree, including `install-stamp.json`, runtime dependencies and the **built** `apps/desktop/dist-webapp` assets. For example, on a disposable Docker host, use `docker create`, `docker cp <container>:/opt/hermes/. "$SOURCE"` and `docker rm` on the following arm64 manifest (no container boot necessary). Match the dependency platform to the driver interpreter. Do not supply a Git checkout with a different login page or renderer.

| Version | Upstream commit | `nousresearch/hermes-agent` arm64 desktop manifest |
|---|---|---|
| 1.0.2 | `750c82d8c6ea29fe0d431cd71d4baef86692eb64` | `sha256:e8a78a80c8ce9ccfd385fd213fd98a4136781cffdede681a425f47694a43f20c` |
| 1.0.1 | `1432f26bd6df5474ce36fb3c77acf4555de283c7` | `sha256:d322bd87a03f4b0d1229753a3f0753085af9917b21f4aeedb70a892d687ebd53` |

```sh
export SOURCE=/absolute/path/to/stock/opt/hermes VERSION=1.0.2
unshare -Urn sh -ec '
  ip link set lo up
  ip address add 192.0.2.10/32 dev lo
  exec python tests/stock_webapp_origins.py "$VERSION" "$SOURCE"
'
```

The `192.0.2.10` address is TEST-NET-1 **inside the test namespace**, not the host or LAN. Every boot uses a fresh home, generated Basic password and empty managed directory. No cookies, tickets or instance configuration are imported. The gateway bind address and port are internal fixtures, not a user-supplied public URL. Each browser resolves exactly its own fixture name; the cloud-like name is first made resolvable in a **second** Chromium process after the first visit. The TLS proxy preserves the request's Host, leaves Origin untouched and reports the actual TLS scheme. Chromium pins only the fixture's ephemeral certificate key. No HTTP interception, wildcard bind, origin grant or identity provider modification is used.

## Native settings inspected

In both releases, `gateway/webapp_listener.py` reads one scalar `webapp.public_url`. `gateway/run_api.py` and `hermes_cli/web_server_boundary.py` turn it into zero or one public hostname; a specific bind accepts its own address, not every DNS name resolving to it. The CLI `--listen` fallback can consult `dashboard.public_url` if the Webapp URL is absent; that is another scalar, not a second origin or a live hostname source. `webapp_access.sign_in_address()` chooses a launch address (declared URL, the bound IP, or the previously registered LAN callback where applicable). It does not publish newly seen browser names into the request gate. The listener, host middleware, Web Access selection and cookie-origin helpers inspected here are unchanged between the release tags. No supported list or discovery source for two independent public names was found on this gateway path. Actual network verdicts are distinct from this source inspection.

## Results: v1.0.2 and v1.0.1

Both versions produced the same receipts. The gateway CLI, login and renderer came from the pinned arm64 releases and ran in fresh network namespaces using a host Python interpreter. Version 1.0.2 also used the release's Python dependency layer; the 1.0.1 comparison used the host dependency environment. This was not an image boot.

| Setup | Primary browser | Independent late browser |
|---|---|---|
| Default loopback bind; no URL; Basic credentials present | `/api/health`: `auth_required=false`; private listener **not forwarded** | Not attempted |
| Gated bind to the fixture IP; no URL; direct HTTP | `GET /` → **400**, `Invalid Host header` | Same 400 |
| Same running gated listener; HTTPS pass-through | `GET /` → **400**, `Invalid Host header` | Same 400 |
| Positive control: loopback bind with only the primary HTTPS URL declared | Normal Basic form → **200**, `/api/auth/me` confirmed the Basic user, ticket **200**, actual renderer WS received `gateway.ready` | `GET /` → **400**, `Invalid Host header`; primary identity still valid |

No login, ticket, or WS was attempted after the 400 on either address. These are native Host rejections *before* a browser Origin check or Basic login, not failed passwords or WebSocket failures. The control demonstrates that the fixture can reach the real login and native transport. It is not a two-origin pass. The positive acceptance command exited **1** on both releases. No chat or assistant reply was tested here.

## Wrapper versus stock gateway

The unchanged 1.0.1 preview (`3ed2f2d`) asks for `test_origin` **before the upstream entrypoint**: a populated disposable owner password plus blank URL produced `invalid HA hostname` and zero managed policy files. Its one-origin provisioner and configured-to-empty entrypoint tests both passed. The preview nginx also has its own 403 rules. Neither explains away a direct stock HTTP response obtained with that entire wrapper absent.

There was no new HAOS candidate or image release. The [earlier disposable HAOS run](https://github.com/thomaskonrad/hermes-agent-ha/actions/runs/48739502645) is separate evidence: the canary opened through actual Supervisor ingress on both names; with shipped defaults the installed 1.0.1 preview did not remain started. That run was not a v1.0.2 trial, a configured login, or a Nabu Casa/Companion device test.
