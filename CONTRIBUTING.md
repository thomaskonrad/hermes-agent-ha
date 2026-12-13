# Contributing

Thanks for helping! This project packages Hermes Agent for Home Assistant. The
app's behaviour is decided by the checks below, so please run them before you
open a pull request.

## Set up

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

You need Docker to build the image and to run the in-image tests.

## Run the checks

```sh
# 1. Official app linter, the same version CI uses (action-app-linter v2.21)
git clone --depth 1 --branch v2.21 https://github.com/frenck/action-app-linter.git /tmp/al
docker build -t local/app-linter:2.21 /tmp/al/src
docker run --rm -v "$PWD:/github/workspace" -w /github/workspace \
  -e INPUT_PATH=./hermes_agent -e INPUT_COMMUNITY=false local/app-linter:2.21
# 2. Host tests (metadata, allowlist, ingress config)
.venv/bin/python -m pytest tests/test_metadata.py tests/test_access.py tests/test_ingress_config.py tests/test_builder_filter.py
# 3. Build the image for both architectures
docker build --platform linux/arm64 -t hermes-agent-ha:dev-arm64 hermes_agent
docker build --platform linux/amd64 -t hermes-agent-ha:dev-amd64 hermes_agent
# 4. Exercise the seeder and Webapp proxy with the image’s dependencies
sh tests/run-in-image.sh hermes-agent-ha:dev-arm64 linux/arm64
# 5. On the Linux Docker host, exercise the gateway with empty options and refusal cases
sh tests/webapp-smoke.sh hermes-agent-ha:dev-arm64
```

CI runs all of these on every pull request. The `Tests` and `Lint` jobs must
pass.

### Local sidebar check

For changes to ingress, also test the installed app on a disposable Home
Assistant OS instance. The smoke test simulates the Supervisor peer and
cannot verify Home Assistant's session or administrator checks.

1. Start with empty options. Open the sidebar as an administrator and verify
   that Hermes offers model setup without asking for a second sign-in.
2. With a test model configured, open the same installation at two addresses
   in separate browser contexts. Send a message on each, restart the app
   and send follow-ups after both connections recover.
3. Check that a new non-admin session cannot open the panel. Check sign-out
   and idle expiry separately. Home Assistant controls the ingress session.
4. Test a phone in portrait with nonzero safe-area insets. In Chromium, use
   a 402 × 874 viewport and send `Emulation.setSafeAreaInsetsOverride` with
   `{"insets":{"top":62,"bottom":34}}` before opening Home Assistant. A phone
   viewport alone misses the extra gap below the header. Ask for a long reply,
   tap Send on a follow-up, rotate to landscape and back, and repeat. Check
   that the entire row of controls stays visible. Record real device testing
   separately from emulation.

## Pull requests

- Keep changes focused. One topic per pull request.
- Add or update a test for any behaviour change.
- Follow the release rules below for version numbers and changelog entries.
- Do not commit secrets, `.env` files, tokens or options fixtures with real
  values.

## Versions and release notes

- **Routine maintenance:** Leave `version` in `hermes_agent/config.yaml` and the
  upstream image pin in `hermes_agent/Dockerfile` unchanged. Put user-visible
  changes under `## Unreleased` in `hermes_agent/CHANGELOG.md`. Merging the PR
  does not publish an image; these changes ship with the next stable Hermes release.
- **Stable Hermes release:** The daily sync proposes the exact upstream `X.Y.Z`
  as the app version, whether upstream changed the major, minor or patch number.
  The release PR updates the image pin and includes the pending `Unreleased`
  notes under `## X.Y.Z`. Leave previously published entries intact.
- **Urgent app-only hotfix:** If the fix cannot wait, open a manual PR. Keep
  the upstream image pin unchanged, set `version` in `hermes_agent/config.yaml`
  to `X.Y.Z.N`, and add a matching `## X.Y.Z.N` changelog entry describing
  what ships. `N` is a positive integer: start at `1` and increment it for each
  further hotfix on the same upstream release. Merge through the usual checks;
  the manifest version change triggers publishing. The next stable upstream
  release drops the suffix (for example, `0.23.6` → `0.23.6.1` → `0.23.7`).
- **Failed publish:** Open the Builder run for the original version-changing
  push to `main` and choose **Re-run failed jobs**. If the fix requires a code
  change, release it through a new version-changing PR; never reuse the tag.

## Ground rules

- **Least privilege.** The app gets no Supervisor, Home Assistant admin or
  Docker access. New permissions need a clear reason in the pull request.
- **Documentation is for users.** Write `hermes_agent/DOCS.md` for people who
  run Home Assistant, not for developers. Avoid internal names in user-facing
  text.
- **Claims need evidence.** If something is not verified on a real Home
  Assistant installation, say so in the documentation.

## Security issues

Do not open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).

## Code of conduct

Participation is governed by the [Code of Conduct](CODE_OF_CONDUCT.md).
