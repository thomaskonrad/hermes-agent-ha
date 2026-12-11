# Gateway Webapp panel candidate (not active)

The candidate in `hermes_agent/rootfs/etc/hermes-webapp/` is separate from the classic dashboard configuration. Nothing selects it at boot. Do not point the proxy at a private-launch gateway: an authenticated Supervisor hop does not sign in a Hermes owner. No migration, new tab, change of permissions, or published port is part of this change.

## Reproduce the component checks

- Run `python -m pytest tests/test_webapp_proxy.py` with the project development dependencies and stock nginx 1.23 or later (1.x). The tests launch alternate processes on loopback and exercise the real nginx files against controlled responses.
- Inside the pinned Hermes Python environment with its built Webapp, Playwright, Chromium and nginx, run `python tests/webapp_socket_probe.py`. The probe starts a disposable basic-auth provider, the real gateway, and the candidate behind a small stand-in for the ingress path. Chromium signs in under a relative iframe, gets a fresh socket ticket for each of two dials, performs `session.list`, loads the renderer, and signs out. No secrets or existing profile are required. This is a component test, not a Supervisor, cloud or mobile test.

## Activation is gated

Framing uses `'self'`; it does not depend on enumerating HA domains. The WebSocket's **Origin authorization** is different. The fixture supplies one independently declared public origin to both the gateway and the proxy. In the 1.0.1 preview, the package still configures one `webapp.public_url` on the owner-gated loopback listener. An arbitrary local alias and a separate cloud hostname are not both declared by this setting. Adding both to nginx's map alone would not authorize them at the gateway. Do not populate the map from incoming forwarded headers, drop the browser Origin, or change it to loopback.

The candidate must not replace the sidebar until there is a supported way to establish eligible origins for all routes, and an owner-gated listener can be provisioned without exposing a private launch surface. Check cold start, visible owner data, logout, reconnect and Wi-Fi/mobile-data switching through real Supervisor ingress (LAN, Nabu Casa, iOS and Android). A browser `101` at the outside hop is not sufficient. In particular, the component RPC check does not exercise every Desktop UI action or demonstrate a populated session list.

References: [HA ingress](https://contributors.home-assistant.io/apps/guides/ingress/), [Core ingress forwarding](https://github.com/home-assistant/core/blob/2026.12.1/homeassistant/components/hassio/ingress.py), [Hermes v1.0.1 host and origin checks](https://github.com/NousResearch/hermes-agent/blob/v1.0.1/hermes_cli/web_server_boundary.py), [owner authentication](https://hermesagent.com/docs/user-guide/features/webapp-auth).
