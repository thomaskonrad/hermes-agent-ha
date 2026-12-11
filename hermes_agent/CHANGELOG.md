<!-- https://contributors.home-assistant.io/apps/guides/presentation/#changelog -->
## 1.0.1-verify.1

Verification only: with both settings empty the sidebar can show a locked status without starting Hermes or issuing an owner credential. This does not enable chat.

## 1.0.1-beta.1

- Updates the test app to Hermes Agent 1.0.1. Continue to sign in as `hermes` at the one Home Assistant address selected in the test app. This update does not change sign-in or address selection.
- The Wi-Fi 403 and a clipped chat composer have not been verified as fixed on a phone.

## 1.0.0-beta.2

- Sign in to the test Webapp as `hermes` instead of `owner`. The account still has owner access, and your configured test password stays the same.
- The password setting now shows the username in both English and German.

## 1.0.0-beta.1

- Separate, source-built Webapp test app with its own data, a manually selected HA address and an independent `owner` login. No upgrade or migration of the stable app.

## 1.0.1

- Runs Hermes Agent 1.0.1 (was 1.0.0).

## 1.0.0

- Runs Hermes Agent 1.0.0 (was 0.23.6).

## 0.23.6

- The app version now matches the bundled Hermes Agent version again. This
  updates the app from 0.1.4; both releases run Hermes Agent 0.23.6.
- Routine packaging fixes ship with the next stable Hermes release. Only an
  urgent app-only fix gets an extra number, such as 0.23.6.1.

## 0.1.4

- Runs Hermes Agent 0.23.6 (was 0.23.5). No other app changes.

## 0.1.3

- Runs Hermes Agent 0.23.5 (was 0.23.4). No other app changes.

## 0.1.2

- Runs Hermes Agent 0.23.4 with its dashboard in the Home Assistant sidebar.
- Fixed: the Chat and System tabs showed a black page. The lazy-loaded parts
  of the dashboard failed to load behind the Home Assistant sidebar. Other
  tabs were not affected. Verified with a simulated Home Assistant ingress,
  not yet on a real Home Assistant installation.
- The Hermes version is unchanged.

## 0.1.1

- Runs Hermes Agent 0.23.4 with its dashboard in the Home Assistant sidebar.
- New app icon and logo: the Hermes Agent artwork from the upstream project
  (MIT), replacing the previous picture. The Hermes version is unchanged.

## 0.1.0

- Runs Hermes Agent 0.23.4 with its dashboard in the Home Assistant sidebar.
- New version scheme. The app version is X.Y.Z and no longer copies the Hermes
  version. A new Hermes patch release or an app fix raises Z. A new Hermes minor
  release raises Y and resets Z to 0. The Hermes version is named in each entry.
- The version numbers used before this release are retired. Install 0.1.0.
- Upgrading over existing data has not been tested on a real installation yet.
  Read Hermes' release notes first, and make a backup before you update.
