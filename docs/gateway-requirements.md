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

The contract is in `docs/dev/signin-contract.md`. (The orchestrator will paste it here.)

## 7. Company accounts

- Invites: an admin invites people by email and removes them.
- Caps: a spend cap per person and per team.
- Model allow-list: the admin chooses which models a company's keys may use.
- Usage by team: spend and tokens per team and per month.
- Per-person views are opt-in: admins see per-person usage only when the company turns it on, and people can see what is shared.
- Data controls per key or company (retention, zero data retention, EU region, PII masking): see [DATA.md](DATA.md).
