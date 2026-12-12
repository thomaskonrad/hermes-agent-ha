# Hermes Agent for Home Assistant

Run [Hermes Agent](https://github.com/NousResearch/hermes-agent), a self-hosted
AI agent, on your Home Assistant. It adds **Hermes Agent** to your sidebar.

> **Experimental.** The sidebar has been tested on a local Home Assistant OS
> virtual machine. [Dashboard access](hermes_agent/DOCS.md#dashboard-access)
> uses your Home Assistant administrator session. All administrators share
> one Hermes workspace.

## Install

Click the button to open your Home Assistant with this repository already
filled in:

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fthomaskonrad%2Fhermes-agent-ha)

Or add `https://github.com/thomaskonrad/hermes-agent-ha` under
**Settings → Apps → Install app**, using the ⋮ menu → **Repositories**. The
requirements, the steps and the options are in
[the documentation](hermes_agent/DOCS.md).

## Updates

The app version matches the stable Hermes Agent release it contains, including
the major version. Routine Home Assistant fixes ship with the next Hermes
release. A fourth number marks an urgent fix to the app only: for example,
`0.23.6.1` still runs Hermes `0.23.6`. See the [app changelog](hermes_agent/CHANGELOG.md)
for what changed.

## About this project

This is an unofficial packaging of Hermes Agent for Home Assistant. It is not
made by or affiliated with Nous Research.

It was built with the help of an AI coding agent (Cline), and
reviewed and maintained by a human. Changes are tested before they are merged,
but treat the app as experimental.

- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)

## License

This app wrapper is licensed as described in [LICENSE](LICENSE). Hermes Agent
is licensed by Nous Research; see [NOTICE](NOTICE) for attribution.
