# Hermes Agent Webapp (Test)

This branch is an experiment, not an update to Hermes Agent. Install it alongside the normal app and the browser preview. Supervisor creates a separate app data volume. Do not restore or copy another app's data. No model key, Home Assistant token, WhatsApp pairing or other production credential is needed to test sign-in and the sidebar. New installations start without your previous sessions.

1. In **Settings → Apps → Install app → ⋮ → Repositories**, add `https://github.com/thomaskonrad/hermes-agent-ha#webapp-test` (including the branch suffix). Leave your other repositories in place.
2. Install **Hermes Agent Webapp (Test)**. HA builds it locally on your 64-bit machine; allow time and disk space for the desktop base image. No stable release or test image is published by this branch.
3. Before starting, set **test_origin** to the address you actually use for HA: scheme, hostname or IP, and non-default port if any. No path, trailing slash or explicit default port. Prefer HTTPS (including your own Nabu Casa address); plain HTTP is accepted only with a literal private LAN IP and exposes your test password in transit, so use only a trusted LAN. Do not enter ingress URLs, tokens or passwords here.
4. Generate a new password in your password manager and enter it in **owner_password** in HA. Use at least 16 printable characters and 8 distinct characters. Start **only the test app**, turn on **Show in sidebar** if needed, and sign in as **owner** using that new password.
5. Check that the session list is empty, the dashboard stays in the sidebar and logout works. To try the other address, change **test_origin** and restart just this app; log in again. One address at a time is intentional. For a Companion App test, use the same address the app has selected.

The preview has no published host ports or HA API access. Uninstall only **Hermes Agent Webapp (Test)** when finished; remove only the `#webapp-test` repository. A test failure is not a reason to clear data in the normal app.
