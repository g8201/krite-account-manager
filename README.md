# Krite Account Manager

A Windows account manager with one bilingual application and an Amethyst interface.

## Interface

- Accounts has All accounts and From bulk import views.
- The current account panel shows its avatar, SteamID and local Steam session status.
- Add account opens a sliding form on the right.
- Bulk import has input and results side by side with a save/launch mode selector.
- Notifications are compact and show an account avatar for successful sign-in.
- RU / EN switches the interface language and preserves unsaved input.
- Groups are temporarily removed, including the menu, filters and membership labels.

On startup the application removes old group names and memberships from account history and known JSON history backups. Account records, credentials, pins and Steam game files are preserved.

## Installation and build

The installer uses branded dark styling and offers a choice of installation language. It installs one executable. The application's language can be changed later.

Run build.cmd on Windows with Python 3.12 and Inno Setup 6.7.4. It generates the English module and installer artwork, runs tests, builds launcher.py with the pinned PyInstaller and compiles installer.iss.

GitHub Actions builds and publishes the installer and its SHA-256 checksum. app_en.py is generated from app.py through make_english.py. Both language modules are included in the unified executable.

## Performance and tests

Cached navigation, segmented controls, scrolling, the drawer and notifications target 144 Hz. Cached control surfaces are rebuilt on size or DPI changes. Motion updates their coordinates. A high-resolution Windows timer is active during visible animation.

The synthetic Windows suite covers 1000-account scrolling, source filtering, checkbox centering, control bounds at different DPI scales, language switching, account-state migration and silent installer upgrades. Measured frame times depend on the machine, system load and monitor refresh rate.

Run python -m unittest discover -s . -q for the automated suite. No real account authentication is required by the synthetic tests.

## Data

Account history and avatar cache are under %LOCALAPPDATA%\krite-token-login. Steam data and backups remain on the user's computer. Credentials supplied by the user are protected with Windows DPAPI. Clipboard contents are read only on an explicit paste action.

Bulk import supports 1–1000 tokens, one per line, up to 4 MB. Save-only mode leaves Steam closed. Launch mode starts the last saved account. Existing reports, duplicate handling and rollback behavior are preserved.

The displayed status identifies the observed local Steam client session. It does not claim remote persona availability. Successful real-account sign-in depends on Steam and any required confirmation.

Never commit credentials, Steam directories, caches or CI-generated build_info.py.

See UPSTREAM.md for implementation provenance. The project is distributed under GNU GPLv3 through LICENSE. Third-party dependencies retain their respective licenses.
