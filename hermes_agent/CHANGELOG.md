<!-- https://contributors.home-assistant.io/apps/guides/presentation/#changelog -->
## 1.1.3

- Runs Hermes Agent 1.1.3 (was 1.1.2).

## 1.1.2.1

- Connect Hermes Mobile to the gateway on a trusted LAN or VPN. Access is
  off by default. Enable it with a new 64-character alphanumeric token and
  restart. HTTP does not encrypt tokens or chats.
- Home Assistant reserves TCP port 9121 even when mobile access is off.
  If another app uses it, choose a free port under Network before starting.

## 1.1.2

- Runs Hermes Agent 1.1.2 (was 1.1.1).

## 1.1.1

- Runs Hermes Agent 1.1.1 (was 1.1.0).

## 1.1.0

- Runs Hermes Agent 1.1.0 (was 1.0.8).

## 1.0.8

- Runs Hermes Agent 1.0.8 (was 1.0.6).

## 1.0.6

- Runs Hermes Agent 1.0.6 (was 1.0.4).

## 1.0.4.1

- Fixed a startup conflict that could prevent the Hermes dashboard from
  opening in the Home Assistant sidebar. Your saved settings stay unchanged.

## 1.0.4

- Runs Hermes Agent 1.0.4 (was 1.0.3).

## 1.0.3.1

- Fixed a gap above the chat that pushed the Send button off the bottom
  of the screen on iPhones in portrait mode. Tested with simulated screen
  insets in Home Assistant. Verification on a physical iPhone is pending.

## 1.0.3

- Runs Hermes Agent 1.0.3 (was 1.0.2).

## 1.0.2.2

- Open Hermes Desktop from any of your Home Assistant addresses without a
  separate Hermes password or URL setting. Update Home Assistant Core and
  Supervisor to 2026.11 or later first.
- **All Home Assistant administrators now share full access to Hermes**,
  including chats, tools and saved credentials. Existing app sessions can
  remain valid after sign-out or a change in permissions.
- Update the existing app to keep your data. The old URL and password
  settings are ignored. The bundled Hermes version is still 1.0.2.

## 1.0.2.1

- The sidebar opens Hermes Desktop. After updating, set **Home Assistant URL**
  and **Hermes password** in the app configuration, save and start the app.
  Sign in as `hermes`. Use the same Home Assistant address each time.
- Existing Hermes data stays in the same app. The bundled Hermes version is 1.0.2.

## 1.0.2

- Runs Hermes Agent 1.0.2 (was 1.0.1).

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
