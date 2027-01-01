# Sign in with meshpool: backend contract

This is what the meshpool sign-in service must answer so the desktop app (`app/meshpool_harness/core/meshpool_signin.py`)
can sign a user in and receive their meshpool API key. Two flows are used:

- **Browser**: OAuth 2.0 authorization code with PKCE (RFC 6749, RFC 7636, S256 only), redirect to a loopback address
  (RFC 8252). Used by first-run setup in the app and by `meshpool login`.
- **Device**: OAuth 2.0 device authorization grant (RFC 8628). Used by `meshpool login --device`.

The app is a public client: it has a client id and no client secret.

## Client settings

All live in the app's settings table (`config.py`). Nothing runs unless the flag is on.

| Setting | Meaning |
|---|---|
| `MH_MESHPOOL_SIGNIN` | `1` (default from 0.0.46): on, so for meshpool signing in is the only way to connect and there is no key box or key fallback. `auto`: on only when the sign-in service for the gateway in use accepts the app (see "How the app decides sign-in is available" below). `0` off. Off: no sign-in UI, `meshpool login --device` and `--browser` say it is not turned on, `POST /api/signin` answers 403, and `/oauth/callback` treats sign-in states as unknown. On: for meshpool, signing in is the only way to connect; setup and Settings show no key box. |
| `MH_SIGNIN_AUTHORIZE_URL` | Authorization endpoint. |
| `MH_SIGNIN_TOKEN_URL` | Token endpoint (both flows). |
| `MH_SIGNIN_DEVICE_URL` | Device authorization endpoint. |
| `MH_SIGNIN_CLIENT_ID` | The app's client id. |

Every endpoint must be `https://`. The app refuses `http://` except for loopback hosts (`127.0.0.1`, `localhost`,
`::1`), which exist only for tests.

## How the app decides sign-in is available

With `MH_MESHPOOL_SIGNIN=auto` (the default in 0.0.44 and 0.0.45; from 0.0.46 the default is on, and the same check
decides only whether a sign-in may start and whether the server choice below is shown) the app asks the sign-in
service once and keeps the answer
(6 hours when yes, 15 minutes when no, 1 minute when nothing answered; the yes or no is kept in the data folder as
`signin_probe.json`):

1. `GET {service}/.well-known/openid-configuration`. If it answers 200 with `scopes_supported`, that list must contain
   `meshpool.api_key`.
2. `GET {MH_SIGNIN_AUTHORIZE_URL}` with the full authorization request of section 1 (client `meshpool-desktop`, a
   loopback `redirect_uri` on a random port, PKCE S256), following no redirect. Any answer below 400 (the sign-in page,
   or a redirect to it) means the service accepts the app; a 4xx means it does not.

The service is built in: `https://id.meshpool.ai` with client `meshpool-desktop`, whatever gateway is set (0.0.49: there
is no staging sign-in). The settings above override it.

### Sign-in only, production only (0.0.47)

From 0.0.46 the app has no key box for meshpool at all, also not after a failed sign-in. From 0.0.47 it also has no
server choice: the app signs in on production (`id.meshpool.ai`, for the gateway `llm.meshpool.ai`).

- Before the browser opens, the app runs the check above for meshpool's own service (not for addresses set by hand).
  If production fails it, the app opens nothing and says: "Sign-in is not switched on yet on meshpool's side. Nothing
  was changed. Try again later, or ask your meshpool contact." When nothing answered, it says to check the internet
  connection.
- When the kept answer is no, pressing Sign in asks the service again (0.0.52), so the app works as soon as the service is
  switched on.
- While the app waits (0.0.52) the person can open the page again, copy its link or cancel. After a success the app window
  comes to the front, and a reload of the last page says again that they are signed in.
- No staging (0.0.49): the hidden staging fallback is removed. Sign-in goes to `id.meshpool.ai` even when
  `MESHPOOL_BASE_URL` names `llm.stg.meshpool.ai`, and a settings file saved on the staging gateway (0.0.46's server
  switch) is moved back to production at start, with its staging key dropped so the next chat asks to sign in.
  `meshpool_server` is always `production` (or `custom` for a gateway set by hand); `meshpool_server_choice` is false.
- The 0.0.46 `POST /api/signin {"action": "server"}` is gone (400, Unknown sign-in action).

### Production checklist (id.meshpool.ai)

Checked on 20 Dec 2026: staging passes both checks, and a full staging sign-in passed by hand (sign in, chat, the "Desktop app – …" key appears on app.stg.meshpool.ai, revoking it makes the next chat ask to sign in again). Production fails both checks. For production sign-in to switch on in
every 0.0.44 app by itself, with no app release, `id.meshpool.ai` needs:

1. A public client `meshpool-desktop` (no secret), with PKCE S256 required.
2. Redirect URIs: `http://127.0.0.1:{any port}/oauth/callback` (RFC 8252 7.3). Today it answers 400 "invalid client_id
   or redirect_uri".
3. The scope `meshpool.api_key`, listed in `scopes_supported` of its discovery document. Today the list is `openid`,
   `profile`, `email` only.
4. The token response of section 2 carries `meshpool_api_key`: a key `https://llm.meshpool.ai/v1` accepts, made for the
   signed-in user and named "Desktop app – …" on their API keys page, so revoking it there signs that computer out.
5. Production accounts sign in as they do on meshpool.ai today (whatever login methods production uses).

`python3 testkit/signin_probe.py` runs the same checks against staging and production and prints what is missing.

## Who can sign in

**The backend never creates accounts.** It signs in only users a company admin has already invited. A user who
authenticates but has not been invited gets the error `not_invited` (see Errors). The app shows: "This account has not
been invited to meshpool yet. Ask your company admin to invite you, then try again." There is no sign-up path through
this service.

## Scope

One scope: `meshpool.api_key`. It asks for a meshpool API key scoped to the signed-in user (their company, their
limits). The backend may issue a new key per sign-in or return the user's existing app key; either way the key must be
one the gateway `https://llm.meshpool.ai/v1` accepts as `Authorization: Bearer <key>`.

## 1. Authorization request (browser)

The app opens:

```
GET {MH_SIGNIN_AUTHORIZE_URL}?response_type=code
    &client_id={MH_SIGNIN_CLIENT_ID}
    &redirect_uri=http://127.0.0.1:{port}/oauth/callback
    &scope=meshpool.api_key
    &state={random, 32 chars, URL-safe}
    &code_challenge={BASE64URL(SHA256(code_verifier)), no padding}
    &code_challenge_method=S256
```

- `redirect_uri` is always `http://127.0.0.1:{port}/oauth/callback`. The port changes every launch, so the backend must
  accept any port on `127.0.0.1` for this client (RFC 8252 section 7.3), and must reject any other host or path.
- Only `S256` is allowed. A request without `code_challenge` must be refused.
- The backend must return `state` unchanged. The app refuses a redirect whose `state` it did not issue, or one it has
  already used, or one older than 15 minutes.

On success the backend redirects to:

```
http://127.0.0.1:{port}/oauth/callback?code={one-time code}&state={state}
```

On failure:

```
http://127.0.0.1:{port}/oauth/callback?error={code}&state={state}[&error_description=...]
```

with `error` one of `access_denied` (the user cancelled), `not_invited`, `invalid_request`, `invalid_scope`,
`unauthorized_client`, `server_error`. The app does not show `error_description`; it maps the code to its own words.

The code must be single use and expire within 10 minutes.

## 2. Token exchange (browser)

```
POST {MH_SIGNIN_TOKEN_URL}
Content-Type: application/x-www-form-urlencoded
Accept: application/json

grant_type=authorization_code
&code={code}
&redirect_uri={the same redirect_uri as in step 1}
&client_id={MH_SIGNIN_CLIENT_ID}
&code_verifier={the PKCE verifier, 64 chars}
```

The backend must check that `code_verifier` matches the `code_challenge`, that `redirect_uri` and `client_id` match the
authorization request, and that the code was not used before.

Success, `200`:

```json
{
  "access_token": "opaque, may be ignored by the app",
  "token_type": "Bearer",
  "expires_in": 3600,
  "scope": "meshpool.api_key",
  "meshpool_api_key": "the user's meshpool API key",
  "email": "user@company.example"
}
```

- **`meshpool_api_key`** (required) is the key the app saves. It is the only field the app needs.
- `email` (optional) may be shown as "signed in as".
- `access_token` is required by OAuth but the app does not use it today. No refresh token is needed: the API key is
  the long-lived credential.

The response must carry `Cache-Control: no-store` (RFC 6749 section 5.1).

## 3. Device authorization (terminal)

```
POST {MH_SIGNIN_DEVICE_URL}
Content-Type: application/x-www-form-urlencoded

client_id={MH_SIGNIN_CLIENT_ID}&scope=meshpool.api_key
```

Success, `200`:

```json
{
  "device_code": "opaque",
  "user_code": "WDJB-MJHT",
  "verification_uri": "https://meshpool.ai/device",
  "verification_uri_complete": "https://meshpool.ai/device?user_code=WDJB-MJHT",
  "expires_in": 900,
  "interval": 5
}
```

`verification_uri` and `verification_uri_complete` must be `https`. The app prints both and the user code.

## 4. Device token polling (terminal)

Every `interval` seconds:

```
POST {MH_SIGNIN_TOKEN_URL}
Content-Type: application/x-www-form-urlencoded

grant_type=urn:ietf:params:oauth:grant-type:device_code
&device_code={device_code}
&client_id={MH_SIGNIN_CLIENT_ID}
```

Answers:

| Status | Body | App does |
|---|---|---|
| 200 | same as section 2, with `meshpool_api_key` | saves the key, stops |
| 400 | `{"error": "authorization_pending"}` | keeps polling at the same interval |
| 400 | `{"error": "slow_down"}` | adds 5 seconds to the interval for the rest of the flow, keeps polling |
| 400 | `{"error": "access_denied"}` | stops: "Sign-in was cancelled. Nothing was changed." |
| 400 | `{"error": "expired_token"}` | stops: "The sign-in took too long and expired. Start again." |
| 400 | `{"error": "not_invited"}` | stops with the not-invited message above |

The app also stops on its own once `expires_in` has passed.

## Errors

All error responses are JSON, `{"error": "<code>", "error_description": "<optional>"}`, with status 400 (401 for
`invalid_client`). The app maps codes to plain words and never shows the backend's description text:

| `error` | Shown to the user |
|---|---|
| `not_invited` | This account has not been invited to meshpool yet. Ask your company admin to invite you, then try again. |
| `access_denied` | Sign-in was cancelled. Nothing was changed. |
| `expired_token` | The sign-in took too long and expired. Start again. |
| `invalid_grant`, `invalid_request` | This sign-in link expired or was already used. Start again from meshpool. |
| `invalid_client`, `unauthorized_client`, `unsupported_grant_type`, `invalid_scope` | Sign in with meshpool is not set up on this computer. Ask your IT team. |
| `no_seat` | This account has no seat in a workspace. Ask your workspace admin to add you. |
| `api_keys_disabled` | Your workspace does not allow keys for the app. Ask your workspace admin to turn them on. |
| `key_limit_reached` | You have the most keys allowed. Delete one you no longer use on meshpool.ai under API keys, then sign in again. |
| `workspace_not_ready` | Your workspace is still being set up. Try again in a few minutes. |
| `server_error` | meshpool had a problem on its side. Try again in a few minutes. |
| anything else | meshpool did not finish the sign-in (code). Try again. |

A `200` without `meshpool_api_key` is shown as "meshpool signed you in but sent no key."

## What the app does with the key

1. The key goes through the same function as a pasted key in first-run setup and `meshpool login`
   (`ui/server.py: onboard`): it is cleaned, checked with one small call to the gateway (when the default model is
   off or fails there, up to three other models of its list are tried), and only a key that is accepted is saved, together with the provider settings, to `meshpool.config`, written owner-only.
2. If the gateway refuses the key, nothing is saved and the user sees why.
3. The key is never written to a log, an exception message, a URL, or a reply to the app's web page. The web page only
   ever sees `{"status": "idle" | "pending" | "done" | "error", "message": ...}`. When the status is `done` it also
   carries `no_credit` (true or false). A save that works returns `{"ok": true}`, plus `"no_credit": true` only when
   the account has no credit; `ok` is in that reply, not in the status.
4. A cancelled, denied or failed sign-in leaves the settings file unchanged.
