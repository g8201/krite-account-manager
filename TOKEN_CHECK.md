# Steam client token checker

## Persistent token fix (checker revision 2)

Versions 1.0.41 and 1.0.42 sent ClientLogOff after a successful check and used
`should_remember_password=false`. Rolling back between those versions does not
remove this behavior. The checker now sets the persistent-session flag and
closes only its WebSocket transport. It never sends ClientLogOff, renews a token,
or requests token revocation. Automatic local Steam shutdown and UI fixes remain.

Existing verdicts without `checker_revision=2` become Unconfirmed on account
refresh. Previous state/reason/code/time stay in `token_status_previous` for
diagnosis. This migration does not access or rewrite saved credentials, Steam
files, pins or groups, and never pretends an old token is valid. New server
rejections are still shown as Invalid. A badge does not block the Sign in action.

If Steam already revoked a refresh token, restoring files or clearing a badge
cannot restore its server-side validity; sign in again to obtain a new token.

Sources: [SteamKit persistent-session example](https://github.com/SteamRE/SteamKit/blob/master/Samples/000_Authentication/Program.cs),
[node-steam-user refresh-token logon](https://github.com/DoctorMcKay/node-steam-user/blob/master/components/09-logon.js),
and [DepotDownloader: prevent invalidation on shutdown](https://github.com/Reino-Doce/DepotDownloader/pull/5).
The latter project reports a matching LogOff/AccessDenied failure. The user's
specific server-side token state was not inspected and remains unverified.

Regression tests assert the persistent flag, exactly one outbound CM logon and
no logout on success, repeated use of an unchanged synthetic token, cancellation
cleanup, status migration, and sign-in independently of cached Invalid badges.
These synthetic tests do not establish reuse of a real Steam token.

This revision replaces the former restriction scanner with validity checks for
the saved Steam client refresh tokens already supported by Krite. It does not
query VAC, game bans, Community bans, or matchmaking statistics.

Base: `g8201/krite-account-manager` main commit
`a38ca7493c3bff2a3d79599a69652df505684929` (2026-12-28).
The current AccountCanvas renderer, dimensions, navigation, styling, animations
and Steam preference recovery are preserved. Only the old restriction action
and badge behavior change; token status uses the same canvas positions.

## Operation

Krite closes the local desktop Steam client on a background worker before
checking tokens and waits for shutdown. No tokens are sent if shutdown fails.
It checks again before each token logon and stops if Steam starts during the
batch or process state is unavailable. Steam stays closed after the batch.
A CM logon can affect another session of the same account; this local guard
does not detect other computers.

1. Load the selected account's saved credential through the existing Windows
   DPAPI vault/legacy ConnectCache reader. No credential is sent to a third party.
2. Check JWT format, issuer, client audience, expiry and matching SteamID locally.
   Passing these checks alone never produces Valid.
3. Fetch the public Steam CM directory over HTTPS. Choose up to three TLS
   WebSocket CMs from Valve domains. Reject unexpected hosts and redirects.
4. Send `CMsgClientLogon` (EMsg 5514), putting the refresh token in field 108.
   Use a random logon instance identifier; never request to kick another session.
5. Wait for `CMsgClientLogonResponse` (EMsg 751). Valid requires EResult 1 and a
   matching SteamID/session in the returned envelope. Close the socket without
   sending ClientLogOff (706), preserving the persistent refresh-token session.

The checker shuts down desktop Steam before the batch. It does not write Steam config,
renew refresh tokens, get web cookies, or change persona state. A check is an
actual short authentication attempt and can appear in Steam session history.

## Result handling

The numeric mapping is centralized at the top of `token_status.py`:

- EResult 1: Valid, provided the returned account and session match.
- EResults 5, 15, 17, 18, 26, 27, 43, 51, 77, 114, 121: Invalid for token sign-in.
  This is a direct authentication response, not a separate ban scan.
- Rate limits (25, 84, 87, 105), confirmation/Guard/captcha/agreement requirements,
  timeouts, disconnects and unfamiliar responses: Unconfirmed. Never Invalid.
- Missing or unreadable local credentials: No token. The account itself is not
  declared invalid.

The batch runs sequentially with a cancellable delay. Rate limits and connection,
timeout, or protocol failures stop the remaining batch; unchecked rows stay
Unconfirmed. A new import, sign-in or removal cancels the current generation so
its late results cannot overwrite newer actions. A card click rechecks one
account. Right-click shows reason, EResult and timestamp.

Only checker revision, state, reason, EResult and timestamp are stored in the existing account
history. Results survive account refresh/restart. Reimport resets old status.
The timestamp matters: a token may be revoked after a successful check.

## Protocol provenance

Inspected on 2026-12-28:

- [node-steam-session: refreshAccessToken limitations](https://github.com/DoctorMcKay/node-steam-session#refreshaccesstoken).
  SteamClient token derivation on an unauthenticated Web API/CM request can be
  denied independently of token validity; it is deliberately not the checker.
- [node-steam-user logon implementation](https://github.com/DoctorMcKay/node-steam-user/blob/master/components/09-logon.js):
  client refresh-token logon, protocol version, SteamID envelope and token field.
- [node-steam-user WebSocket transport](https://github.com/DoctorMcKay/node-steam-user/blob/master/components/connection_protocols/websocket.js):
  CM directory selection and `/cmsocket/` transport.
- [Valve protobuf login messages](https://github.com/SteamDatabase/Protobufs/blob/master/steam/steammessages_clientserver_login.proto)
  and [protobuf envelopes](https://github.com/SteamDatabase/Protobufs/blob/master/steam/steammessages_base.proto),
  as extracted in SteamDatabase's protocol repository.
- [Steam message IDs](https://github.com/DoctorMcKay/node-steam-session/blob/master/src/enums-steam/EMsg.ts)
  and [Steam EResult values](https://github.com/DoctorMcKay/node-steam-session/blob/master/src/enums-steam/EResult.ts).

Only the needed protobuf fields are defined in a private descriptor pool. Unknown
Valve fields are handled by protobuf. Envelope and gzip expansion sizes/depth
are bounded. The existing PyInstaller build discovers this Python module and its
pinned `websocket-client==1.8.0` and `protobuf==5.29.2` dependencies.

## Verification

Run from this directory on Windows with Python 3.12:

```bat
build.cmd
```

Or test without building:

```bat
python -m pip install -r requirements-build.txt
python make_english.py
python -m unittest discover -s . -q
```

`test_token_status.py` covers protocol serialization, plain/gzip envelopes,
malformed/oversized messages, identity mismatch, explicit rejections, temporary
failures, throttling, cancellation, persistence and removal. `test_token_ui.py`
uses temporary synthetic accounts in both Windows language variants; it checks
batch and individual buttons, generation cancellation and saved status.

Observed on Windows x64 / Python 3.12.16: all 115 tests passed, including
the existing 1000-account viewport test. Both RU and EN one-file executables
built successfully and opened their main windows, then closed with exit code 0
using isolated temporary application data. No installer was built and nothing
was pushed or published.

A live public directory request and a single synthetic, deliberately invalid
JWT were tested against Steam on 2026-12-28. Steam returned EResult 5; Krite
classified it Invalid. No actual account credentials were read for this probe.
Successful authentication with a real valid token and simultaneous desktop
Steam behavior remain unverified. To verify those, import a token for your own
account, use its Check token badge and confirm a timestamped Valid result while
the desktop client remains usable.
