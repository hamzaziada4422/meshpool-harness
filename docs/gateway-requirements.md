# Gateway requirements

For the owner of the meshpool gateway (`llm.meshpool.ai`). This is a spec of what the app needs, not code. Each item says why it matters and how to check it. `testkit/gateway_probe.py` checks items 1, 2 and 3.

## 1. Sticky routing per conversation

Requests from one conversation must reach the same upstream deployment, so the provider's prompt cache is reused.

- Route on the `prompt_cache_key` request field when present, or on a session header when it is not. Name the header you want and we will send it.
- Check: the same 20K-token prompt sent 8 times, a few seconds apart, should show a high cached share from call 2 on.

## 2. Cached-token counts on every endpoint

Return how many prompt tokens were served from cache on all three:

- `POST /v1/chat/completions`: `usage.prompt_tokens_details.cached_tokens`, also in the final streamed chunk.
- `POST /v1/messages`: `usage.cache_read_input_tokens` (and `cache_creation_input_tokens`).
- `POST /v1/responses`: `usage.input_tokens_details.cached_tokens`.

Why: the app prices cached tokens separately and shows the saving.

## 3. One billed spend counter

- A single counter, the one you bill from, drives both the budget stop and the `x-litellm-key-spend` response header. Today the two can differ, so the app can show a spend that is not what is billed.
- At the budget, stop cleanly: a clear HTTP error with a stable code and message that says the budget is used, not a timeout or a generic 500. In-flight streams may finish.
- Also return `x-litellm-key-max-budget`.

## 4. Intermittent HTTP 400 on streamed chat completions

Some streamed `/v1/chat/completions` calls fail with HTTP 400 and succeed when repeated unchanged. Please find the cause from gateway logs (request ids available on request) and either fix it or return an error body that names the cause.

## 5. Pricing info for the app

The app can show the discount against list prices. It reads it only when the setting `MH_GATEWAY_PRICING_INFO` is on (off by default). Serve it on `GET /v1/models` as a `meshpool` field, or on `GET /v1/meshpool/info`:

```json
{"meshpool": {"discount_pct": 10, "pricing_note": "Prices are set by meshpool and may change."}}
```

The app shows the numbers you return and hard-codes none. Omit the field to hide the line.

## 6. Sign in with meshpool

Copied from [docs/dev/signin-contract.md](dev/signin-contract.md), which is the source of truth.

This is what the meshpool sign-in service must answer so the desktop app (`app/meshpool_harness/core/meshpool_signin.py`)
can sign a user in and receive their meshpool API key. Two flows are used:

- **Browser**: OAuth 2.0 authorization code with PKCE (RFC 6749, RFC 7636, S256 only), redirect to a loopback address
  (RFC 8252). Used by first-run setup in the app and by `meshpool login`.
- **Device**: OAuth 2.0 device authorization grant (RFC 8628). Used by `meshpool login --device`.

The app is a public client: it has a client id and no client secret.

### Client settings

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

### Who can sign in

**The backend never creates accounts.** It signs in only users a company admin has already invited. A user who
authenticates but has not been invited gets the error `not_invited` (see Errors). The app shows: "This account has not
been invited to meshpool yet. Ask your company admin to invite you, then try again." There is no sign-up path through
this service.

### Scope

One scope: `meshpool.api_key`. It asks for a meshpool API key scoped to the signed-in user (their company, their
limits). The backend may issue a new key per sign-in or return the user's existing app key; either way the key must be
one the gateway `https://llm.meshpool.ai/v1` accepts as `Authorization: Bearer <key>`.

### 1. Authorization request (browser)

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

### 2. Token exchange (browser)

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

### 3. Device authorization (terminal)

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

### 4. Device token polling (terminal)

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

### Errors

All error responses are JSON, `{"error": "<code>", "error_description": "<optional>"}`, with status 400 (401 for
`invalid_client`). The app maps codes to plain words and never shows the backend's description text:

| `error` | Shown to the user |
|---|---|
| `not_invited` | This account has not been invited to meshpool yet. Ask your company admin to invite you, then try again. |
| `access_denied` | Sign-in was cancelled. Nothing was changed. |
| `expired_token` | The sign-in took too long and expired. Start again. |
| `invalid_grant`, `invalid_request` | This sign-in link expired or was already used. Start again from meshpool. |
| `invalid_client`, `unauthorized_client`, `unsupported_grant_type`, `invalid_scope` | Sign in with meshpool is not set up on this computer. Ask your IT team, or use your meshpool API key. |
| anything else | meshpool did not finish the sign-in (code). Try again, or use your meshpool API key. |

A `200` without `meshpool_api_key` is shown as "meshpool signed you in but sent no key."

### What the app does with the key

1. The key goes through the same function as a pasted key in first-run setup and `meshpool login`
   (`ui/server.py: onboard`): it is cleaned, checked with one small call to the gateway, and only a key that works is
   saved, together with the provider settings, to `meshpool.config`, written owner-only.
2. If the gateway refuses the key, nothing is saved and the user sees why.
3. The key is never written to a log, an exception message, a URL, or a reply to the app's web page. The web page only
   ever sees `{"status": "idle" | "pending" | "done" | "error", "message": ...}`. When the status is `done` it also
   carries `no_credit` (true or false). A save that works returns `{"ok": true}`, plus `"no_credit": true` only when
   the account has no credit; `ok` is in that reply, not in the status.
4. A cancelled, denied or failed sign-in leaves the settings file unchanged.

## 7. Company accounts

- Invites: an admin invites people by email and removes them.
- Caps: a spend cap per person and per team.
- Model allow-list: the admin chooses which models a company's keys may use.
- Usage by team: spend and tokens per team and per month.
- Per-person views are opt-in: admins see per-person usage only when the company turns it on, and people can see what is shared.
- Data controls per key or company (retention, zero data retention, EU region, PII masking): see [DATA.md](DATA.md).
