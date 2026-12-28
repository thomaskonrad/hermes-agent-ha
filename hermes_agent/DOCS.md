# Hermes Agent Preview

This experimental app runs alongside Hermes Agent. It uses its own data and
starts manually. The first install is empty. Do not copy your regular profile,
credentials or messaging sessions into Preview. All Home Assistant admins can
control this test workspace.

## Install once

1. Use a 64-bit Home Assistant installation with apps (aarch64 or amd64),
   Core and Supervisor 2026.11 or later. Allow free space for a local image
   build and enough memory for the second instance.
2. [Add the Preview repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fthomaskonrad%2Fhermes-agent-ha%23preview) or go to **Settings → Apps → Install app → ⋮ → Repositories**
   and add `https://github.com/thomaskonrad/hermes-agent-ha#preview` including the suffix. Keep the stable repository.
3. Install **Hermes Agent Preview**. Home Assistant builds the app from this
   branch, so installation can take several minutes. Leave automatic updates
   off. For a connection test leave the OpenRouter and Home Assistant fields
   empty. You can set up a separate model provider later to test chat replies.
4. Configure mobile access below if needed, then start **Preview**. To open
   the dashboard as a Home Assistant administrator, enable **Show in sidebar**.

## Future previews

Keep this repository and app installed. Read the Preview changelog and select
**Update** on **Hermes Agent Preview** when a new beta appears. Refresh the
app store if necessary. New builds can replace previous experiments. Stop
Preview between tests to free up resources.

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
- Do not restore a stable backup into Preview or vice versa.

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

- This preview has not been verified on physical Home Assistant hardware,
  over a real VPN or with the official iOS client.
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
