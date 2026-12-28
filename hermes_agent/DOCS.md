# Hermes Agent

> **Experimental.** Sidebar access and chat were tested on a local Home
> Assistant OS virtual machine. Back up Home Assistant before updating.

Hermes Agent is a self-hosted AI agent. It chats with you, remembers things,
learns skills, runs scheduled jobs and can use a browser. This app runs it on
your Home Assistant and adds **Hermes Agent** to your sidebar, where you use
the Hermes dashboard.

## Before you install

You need:

- A 64-bit Home Assistant installation with apps (aarch64 or amd64).
  Update Home Assistant Core and Supervisor to 2026.11 or later before
  installing. Earlier versions lack the administrator checks this app uses.
- About 1.5 GB of free memory and about 4 GB of free disk space for the app.
  These are estimates. More memory helps if you use the browser.
- A model provider. OpenRouter is the easiest choice: create a key at
  [openrouter.ai](https://openrouter.ai). You can also add a provider later,
  inside the Hermes dashboard.

## Install

1. Go to **Settings → Apps → Install app**.
2. Open the ⋮ menu (top right) and choose **Repositories**.
3. Add `https://github.com/thomaskonrad/hermes-agent-ha` and close the dialog.
4. Open **Hermes Agent** in the store and select **Install**.
5. If you want to use the [optional first-start settings](#optional-first-start-settings),
   enter them now. Turn on **Show in sidebar** and start the app.

## Dashboard access

Sign in to Home Assistant as an administrator and open **Hermes Agent** in
the sidebar. You can switch between Home Assistant addresses without changing
settings or restarting Hermes. Use HTTPS when available.

**All Home Assistant administrators have full access to the same Hermes
workspace.** They can read chats, change settings, run commands and use the
credentials you give Hermes. Only install this app if you trust every
administrator with that access.

If you are upgrading, update the existing app. Home Assistant may still
store the old **Home Assistant URL** and **Hermes password** and log warnings
about them. Hermes ignores both settings. You do not need to run a migration
command or create a separate Hermes login.

## Optional first-start settings

| Option | What to enter |
|---|---|
| **OpenRouter API key** | Your OpenRouter key. Leave it empty to choose a provider in Hermes instead. |
| **Home Assistant token** | A long-lived access token from Home Assistant. Lets Hermes control your devices. Use a dedicated user with limited permissions. |

To create a Home Assistant token, go to your user profile → **Security** →
**Long-lived access tokens**, then create one.

**Important:** after the first start, changing these fields does **not** change
Hermes. Manage your keys and tokens inside Hermes instead. Clearing the fields
does not remove keys that Hermes already saved.

## Private access from Hermes Mobile

**Off by default.** This experimental endpoint uses **plain HTTP** and
WebSockets. Anyone who can monitor the connection can read your chats and
steal the token, which gives full control of Hermes without a Home Assistant
login. Only use it on a trusted network. A VPN protects traffic only as far
as its endpoint. The remaining path must also be trusted. The official iOS
app has not yet been verified with HTTP.

1. In your password manager generate a new random 64-character alphanumeric
   token. In **Configuration**, enter it under **Hermes session token** and
   turn on **Private mobile access**. Do not reuse any other credential.
2. Under **Network**, assign a free host port (for example `9121`) to
   **9121/tcp**. Save and restart. Missing or invalid tokens leave mobile
   access off; see **Log** if the connection fails.
3. In Hermes Mobile choose a self-hosted server, **Direct → Token**. Enter
   `http://<private IPv4 address of Home Assistant>:9121` using your chosen
   port, then enter the new token. Do not use the sidebar URL or a Home
   Assistant token. If the client requires HTTPS, do not disable its security
   checks or expose the port publicly.

The [upstream mobile guide](https://hermes-agent.nousresearch.com/docs/user-guide/mobile)
recommends HTTPS and Nous sign-in. This private HTTP test uses Hermes's own
session token instead. Hermes normally installs and enables the official
`hermes-mobile-app-connector` automatically, respecting opt-outs. For push
notifications, check `hermes plugins list` and follow the guide's pairing
steps after connecting. The connector does not expose a network port.

The app accepts private IPv4 clients (10/8, 172.16/12 and 192.168/16,
excluding the Home Assistant bridge). It does not publish this port through
Home Assistant Cloud. Your existing sidebar access is unchanged. **Restrict
both IPv4 and IPv6 at your firewall** to trusted networks. Never forward
this port from the internet or put it behind a public proxy or tunnel:
address translation can make public traffic look local.

To rotate the token, replace it, restart and update the phone. To revoke
access, turn off **Private mobile access**, clear the token and host port,
and restart. Keep backups private; restored settings can restore an old token.

## Using Hermes

Use Hermes Desktop in the sidebar to chat and manage your Hermes settings.

For full documentation of Hermes, see the
[Hermes documentation](https://hermes-agent.nousresearch.com/docs).

## Backups and updates

- The app is designed to be backed up as a whole, including your Hermes
  settings, memories, skills, scheduled jobs and browser logins. **Backups contain secrets** such as
  API keys and tokens, so store them somewhere safe.
- Restoring a backup is intended to bring back the app's data as it was.
- Backup and restore have **not yet been tested** on a real installation.
- Read the app changelog before updating. The app version normally matches
  the Hermes version it runs. Routine Home Assistant fixes arrive with the next
  stable Hermes release. A fourth number (for example, `0.23.6.1`) means an
  urgent Home Assistant app fix; Hermes itself is still `0.23.6`. The next
  stable Hermes release goes back to three numbers.

## Security

- By default the app opens no ports on your network. The optional mobile
  endpoint is separate from the Home Assistant sidebar.
- Home Assistant controls sidebar access. Existing app sessions can remain valid
  after sign-out or a change to an administrator's permissions. In our test,
  Home Assistant rejected the session after 15 minutes of inactivity. An
  open panel can stay connected longer. On shared devices, close the panel
  and clear the browser's site data after signing out.
- The app has no administrator access to Home Assistant, to the Supervisor, or
  to Docker.
- Hermes can run commands inside the app's container, and it can use any
  credentials you give it. The container is not a sandbox for your whole system,
  so only give it the access you are comfortable with.
- Use a non-administrator Home Assistant user for the token.

## Troubleshooting

**The sidebar panel shows an error or is blank right after start.**
Wait a minute. On first start Hermes sets itself up. If it still fails, open the
app's **Log** tab. It names the problem, for example that the Supervisor
address could not be determined. Include that message when you report the issue.

**The app will not start.**
Check the **Log** tab for the first error. Restart the app once after fixing
the problem.

**The sidebar says “403 Forbidden.”**
Check that you are signed in as an administrator and that Home Assistant
and Supervisor are up to date. Reopen the panel after the app finishes
starting. If you use a reverse proxy, check that it preserves the address
and protocol used by your browser and supports WebSockets.

## Known limitations

- Tests used a local Home Assistant OS virtual machine with Core and Supervisor
  2026.12.2, a local model simulator, and Chromium and WebKit. Physical hardware,
  Home Assistant Cloud and the Companion app have not been verified. Phone-sized
  browser tests do not cover the on-screen keyboard on a real device.
- Backup and restore are not yet verified.
- Messaging connectors that need inbound web access (webhooks) do not work
  through the sidebar or the private mobile connection.

## Support and bugs

Report problems on this repository's issue tracker. Questions about Hermes
itself belong to the Hermes project.

## License

This app wrapper is licensed as described in the repository's
[LICENSE](https://github.com/thomaskonrad/hermes-agent-ha/blob/main/LICENSE) file.
Hermes Agent is licensed by Nous Research.
