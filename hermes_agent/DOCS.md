# Hermes Agent

> **Experimental.** Dashboard sign-in and chat were tested on a local Home
> Assistant OS virtual machine. Back up your Home Assistant before updating.

Hermes Agent is a self-hosted AI agent. It chats with you, remembers things,
learns skills, runs scheduled jobs and can use a browser. This app runs it on
your Home Assistant and adds **Hermes Agent** to your sidebar, where you use
the Hermes dashboard.

## Before you install

You need:

- Home Assistant OS or Supervised, on a 64-bit system (aarch64 or amd64).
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
5. Follow the **Dashboard sign-in** steps below. Turn on **Show in sidebar**.

## Dashboard sign-in

Follow these steps on first install and when upgrading from 1.0.2 or earlier.
Update the existing **Hermes Agent** app to keep using its data.

1. Open **Settings → Apps → Hermes Agent → Configuration**. In **Home Assistant URL**,
   enter the address you use in your browser, including the scheme and any
   non-default port. For example, enter `https://example.ui.nabu.casa` for a
   cloud address, or `http://homeassistant.local:8123` on your LAN. Leave off
   the sidebar path and trailing slash. Use HTTPS where available. Plain HTTP
   on a private LAN IP or a `.local` name sends your password without encryption.
2. In **Hermes password**, enter a separate password from your password manager
   with at least 16 printable characters and at least 8 distinct characters.
3. Save, then start or restart the app. Open **Hermes Agent** in the sidebar
   and sign in to Hermes Desktop as **`hermes`** with that password.

The app requires both settings to start. One Home Assistant address works at a
time. Use that same address in the Companion app. To switch addresses or rotate
the password, change the setting, save and restart. Sign in again after a restart.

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

- The app opens no ports on your network. The panel is reachable only through
  the Home Assistant sidebar.
- Only Home Assistant's own Supervisor can reach the dashboard. Other apps and
  devices on your network are refused.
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
Check that the Home Assistant address in the browser matches the configured URL,
including its port. After editing the URL, save and restart the app.

## Known limitations

- Physical Home Assistant hardware, Home Assistant Cloud, and the Companion
  app have not been verified for this release.
- Backup and restore are not yet verified.
- Messaging connectors that need inbound web access (webhooks) do not work
  with this app, because the app opens no ports.

## Support and bugs

Report problems on this repository's issue tracker. Questions about Hermes
itself belong to the Hermes project.

## License

This app wrapper is licensed as described in the repository's
[LICENSE](https://github.com/thomaskonrad/hermes-agent-ha/blob/main/LICENSE) file.
Hermes Agent is licensed by Nous Research.
