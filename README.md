# Hermes Agent Preview

[Add the Preview repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fthomaskonrad%2Fhermes-agent-ha%23preview) and install
**Hermes Agent Preview** alongside the stable app. The first install has its
own empty data. Follow the [setup and safety notes](hermes_agent/DOCS.md).

This is the persistent `preview` test channel. Update the same app for the
next experiment. Check the [changelog](hermes_agent/CHANGELOG.md) first.

## Maintaining the channel

Keep the repository URL, `hermes_agent_preview` slug and manual boot setting.
Build from the pinned Dockerfile, without a manifest image or release tags.
Increment `X.Y.Z-beta.N` for each preview of the same upstream version and
start at `beta.1` for the next upstream version. Keep pushes fast-forward.
Run host tests and verify both image boots before announcing a build.
Never merge the preview packaging into `main` or publish it as stable.
