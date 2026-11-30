# Organization memory contract (preview)

An optional service that shares facts across a team. meshpool asks it for facts that match a task and puts them in the
same memory block as the user's own, marked as from the organization. It is off unless an address is set and the
switch is on. Nothing is sent to it unless the user shares a fact.

Settings: Instructions and memory, "Organization memory (preview)". The section shows when `MH_ORG_MEMORY=1` is set or
an address is already saved. Stored settings: `MH_ORG_MEMORY_URL`, `MH_ORG_MEMORY_KEY`, `MH_ORG_MEMORY_ON`.

## Auth

Every request carries `Authorization: Bearer <key>`. The key is never logged and never put in the memory block. A
missing or wrong key should answer 401.

## Endpoints

All bodies are JSON, UTF-8. Timeout on meshpool's side: 3 seconds.

### GET /v1/org-memory/search?q=&project=&limit=

- `q`: the task text, up to 500 characters. `project`: a project id, may be empty. `limit`: how many facts, 1 to 20.
- 200: `{"facts": [{"id": "string", "text": "string", "updated_at": "ISO 8601, optional"}]}`, best match first.
- meshpool keeps at most 400 characters of each `text` and at most half of the memory budget (about 1,250 characters).

### POST /v1/org-memory/facts

- Body: `{"text": "string, 1 to 400 characters", "project": "string, optional", "client_id": "string, optional"}`
- 201: `{"id": "string"}`. 422 when the text is empty or too long. Sent only when the user chooses "Share with my
  organization" for one fact.

### GET /v1/org-memory/health

- 200: `{"ok": true, "version": 1}`. Used by Test connection.

## Failures

Any timeout, connection error, non-2xx answer or malformed body is treated as "no organization facts". The chat
continues with local memory, meshpool logs one line, and it skips the service for 60 seconds. Facts that contain the
memory block's own tags, or text that looks like an instruction to the system, are dropped.

## Testing locally

`python testkit/org_memory_stub.py 8799 mykey` starts a stub that implements this contract.
