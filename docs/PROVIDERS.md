<img src="../app/meshpool_harness/ui/brand/mark.png" alt="Meshpool" width="44">

# Providers and harnesses

The message box has two separate choices:

- **Agent (harness):** who does the work in a chat. Pick it in the CPU pill. Each agent has a one-line "best at":

  | Agent | Best at |
  |---|---|
  | Meshpool Auto | Picks the best agent per task: quality first, then cost and speed |
  | Meshpool Code | Coding in your project: more fixes solved, for less, than Codex CLI |
  | Meshpool Work | Word, Excel, PowerPoint and PDF, checked before you get them |
  | Pi | Quick, low-cost code fixes |
  | Hermes | Ongoing work: remembers what it learns across chats |
  | Codex | Terminal and command-line work, on GPT models |
  | OpenCode | The open-source coding agent, with its own tools and plans |
  | Claude Code | Anthropic's coding agent, on your own Claude Code sign-in (listed only when `claude` is installed) |

  Codex, OpenCode and Claude Code's ACP adapter install on first use at a pinned version with npx. The meshpool app runs them with its own Node.js, never a copy found on the computer. The first message needs the internet once; when the download fails the chat says so and nothing else runs. In the app, Auto never picks them (it would start a download the user did not choose): they are picked by hand. Auto never picks Claude Code anywhere (see [Claude Code sign-in](#claude-code-sign-in)).

  meshpool also has an engine that is not in this menu: OpenHands, for long software-engineering tasks (see below). The menu does not offer it; Auto may start it, and `meshpool -p --agent openhands` names it.

- **Model (provider):** where inference runs. Pick it in the model pill. A row of tabs comes first: **meshpool** (or your own endpoint), plus **ChatGPT** when sign-ins are on (off by default, see below). The models for that provider are listed below the tabs. A provider that is not set up shows **Sign in** or **Add a key** instead.

Sign-up asks for one provider, and that provider sets the defaults. You can connect more later in **Settings**, **Account and key**, **Providers**.

## Providers

| Provider | Credentials | Agents that can use it | Model id |
|---|---|---|---|
| Meshpool (or another OpenAI-compatible endpoint) | `MESHPOOL_API_KEY`, `MESHPOOL_BASE_URL` | every agent | `deepseek-v4.1-flash` |
| ChatGPT subscription | The Codex sign-in in `~/.codex/auth.json` | every agent (Pi, Hermes, OpenCode and the OpenHands engine through the local relay) | `chatgpt:<model>` |

There is no Claude or Gemini provider: their makers' terms let a subscription sign-in run only their own agents, so the providers above stay the ones every agent can use. The one exception is the Claude Code agent, which can run on your own Claude plan; see the next section. It is not a provider and has no tab in the model picker.

**The sign-ins are off by default.** Decision of 3 Dec 2026: setup (first run and `meshpool setup`), Settings, the model picker and the Agents page offer the Meshpool API key only. The ChatGPT subscription, the Codex agent's ChatGPT sign-in and the Claude Code agent below stay in the code and come back when `MESHPOOL_SIGNINS=1` is set in the environment or in the settings file (`providers.signins_on`). A setup that already runs on a ChatGPT sign-in keeps its ChatGPT models (`providers.chatgpt_shown`), and one on another API key keeps that choice in setup. Settings, Models and providers still takes any OpenAI-compatible key.

## Claude Code sign-in

Decision of 3 Dec 2026, by the maintainer, who accepted the risk below. It reverses the earlier rule that Meshpool does not support Claude accounts, for one agent only.

**What it is.** The Claude Code agent (`claude-agent`) is Anthropic's Claude Code, started through the ACP adapter `@agentclientprotocol/claude-agent-acp@0.109.0`. It runs on whatever Claude Code itself is signed in with on your computer. Settings, Models and providers has a **Claude Code (your Claude plan)** row with **Sign in with Claude**, **Sign out** and **Use for Code chats**; the Agents page has the same Sign in and Sign out.

**What Meshpool does and does not do.**

- Sign in runs `claude auth login --claudeai`. The sign-in completes on Anthropic's own page. Meshpool never asks for, receives, types in or forwards the code or token; it reads the CLI's output only to show Anthropic's link when no browser opens and to catch "couldn't save your login". Sign out runs `claude auth logout`.
- Meshpool never reads Claude Code's credential store (`~/.claude/.credentials.json`, the macOS keychain item, the Windows Credential Manager entry). The row's state comes from `claude auth status --json`, of which Meshpool keeps four fields: `loggedIn`, `authMethod`, `email`, `subscriptionType` (`core/claude_signin.py`).
- Meshpool never calls Anthropic's API with a plan token and has no relay for it. Only the Claude Code agent runs on the sign-in. Meshpool Code, Work, Auto, Pi, Hermes, Codex, OpenCode and OpenHands never do; `providers.SUPPORTS` lists no Claude provider, and a `claude-*` model in Meshpool Code still runs on your API key endpoint.
- Auto never picks Claude Code. You pick it, per chat or as the default Code agent.
- One person, one computer: the app's server answers on 127.0.0.1 only, and nothing offers the sign-in to another person or machine.
- `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN` are never set or removed. When one is set, Claude Code uses it before the plan sign-in, and the agent row says which one runs ("ANTHROPIC_API_KEY from your environment").
- Minimum Claude Code version: 2.1.232. An older one is shown as needing an update and is not used.

**Recommended:** an Anthropic API key (or Amazon Bedrock, Google Cloud's Agent Platform, Microsoft Foundry), which is the method Anthropic tells products built on the Agent SDK to use. Set `ANTHROPIC_API_KEY` in the environment that starts meshpool.

**What Anthropic says.** Anthropic's [legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance), re-read on 3 Dec 2026:

- Claude.ai sign-in (OAuth) is meant only for people who buy Claude Free, Pro, Max, Ultra, Team and Enterprise plans, for ordinary use of Claude Code and Anthropic's own apps.
- Products built on Claude, including Agent SDK products, should use an API key. Third parties may not offer Claude.ai login in their own apps, may not route requests through Free, Pro, Max or Ultra credentials for their users, and may not collect, store or intermediate Claude.ai credentials or session tokens. Sign-in must complete through Anthropic's own flow.
- This does not stop an end user from signing in to the unmodified Claude Code binary with their own plan.
- Plan usage limits assume ordinary, individual use. Anthropic may enforce these rules without notice.
- New since 6 Oct 2026: running Claude Code in a product requires agreeing to Anthropic's Commercial Terms of Service (unless agreed otherwise), keeping the binary unmodified with every sign-in method intact, and having each end user sign in with their own key or plan. A product may say in plain text that it runs Claude Code, but may not use the Claude Code or Anthropic names or logos in its own product or feature names, or suggest Anthropic endorses it.

**Terms.** Meshpool takes the same position as Meshpool Bot, which runs the same adapter. Meshpool does not sell, resell or pay for Claude usage. Claude Code signs in with your own plan or key, and your own agreement with Anthropic applies to all of that usage. Meshpool does not check that your use agrees with Anthropic's terms, and Anthropic can limit or close an account that breaks them. Meshpool has not signed Anthropic's Commercial Terms for this, and Anthropic has not confirmed that a plan sign-in used through Meshpool is allowed. For your own use case, Anthropic tells you to [contact sales](https://www.anthropic.com/contact-sales). This section is not legal advice: it describes how Meshpool starts Claude Code and what Anthropic publishes.

To keep to the naming rule, the row says in plain text that it runs Claude Code ("Claude Code (your Claude plan)"), and no Meshpool product or feature is named after Claude Code or Anthropic or uses their logos.

**Risk by use.**

| Use | Risk with a Claude plan sign-in |
|---|---|
| Your own work, on your own computer, with you at it | Unclear. You sign in to Anthropic's unmodified CLI on Anthropic's page, which Anthropic allows, but Meshpool starts that sign-in and drives the agent. Scheduled tasks or long unattended runs on the Claude Code agent can go past "ordinary, individual" use. |
| Sharing it with other people (a shared computer, a team, a hosted server) | Not supported. Other people's requests would run on one person's plan. Meshpool does not offer it. |

**How the agent is started.** `npx -y @agentclientprotocol/claude-agent-acp@0.109.0` in the chat's folder, with the environment of meshpool minus what a parent Claude Code session leaves (`CLAUDECODE`, `CLAUDE_CODE_SESSION_*`, `CLAUDE_CODE_ENTRYPOINT` and the others in `claude_signin.SESSION_VARS`; the three `CLAUDE_CODE_HOST_AUTH_*` names stay). `CLAUDE_CODE_EXECUTABLE` is removed too: with it the adapter passes the chat's MCP servers, keys included, on the command line; without it they go over stdin to the Claude Code CLI the adapter brings (Anthropic's `@anthropic-ai/claude-agent-sdk` package, unmodified). That CLI shares the sign-in of the `claude` you installed. The adapter reports the client name `meshpool-harness` (`CLAUDE_AGENT_SDK_CLIENT_APP`); the CLI's entry point is left as the adapter sets it.

- **Modes:** Ask is the adapter's Manual mode (`default`), Accept edits is `acceptEdits`, Full access is `bypassPermissions` (Manual in a session where the adapter does not offer it, and meshpool approves each request), Plan is `plan`. Undo scans the folder per turn and covers every mode.
- **Sandbox:** Claude Code's command sandbox is on for every chat, it refuses to start rather than run commands unsandboxed, no command runs outside it, and commands may write only inside the chat's folder (`session/new` `_meta.claudeCode.options.sandbox`). Sandboxed commands still ask meshpool. Where the sandbox cannot start (on Linux it needs bubblewrap and socat) the chat says so and another agent must be used.
- **Helpers:** meshpool's MCP servers are passed in `session/new`, as for the other agents.

The packaged app offers Claude Code too (phase 1): the adapter starts with the app's own npx, and `claude` is the one installed on the computer. A copy of `claude` managed by meshpool is not part of this change.

A model's provider is a prefix on its id. An id with no prefix runs on the API key endpoint. `app/meshpool_harness/providers.py` turns the id into the endpoint, key and wire to use. It also lists each provider's models for the picker and records which agents can use which provider (`SUPPORTS`). `harnesses.credentials()` gives each agent the environment and config its process starts with, for the provider of the chat's model.

In a running Codex chat, a model from another provider starts a new chat, because Codex signs in once when it starts.

## The OpenHands engine

OpenHands (the OpenHands CLI 1.16.0 and the OpenHands SDK, MIT) is an engine meshpool runs for long, multi-file coding tasks. The user sees meshpool: the chat says "Working on this with the OpenHands engine.", and the first start says it downloads itself once. It runs as `uvx --exclude-newer 2026-11-14 --from openhands==1.16.0 python -I openhands_launch.py acp`, driven by the same ACP client as Codex, OpenCode and Hermes (`app/meshpool_harness/harnesses/acp.py`), in the chat's folder, with the chat's model and key, meshpool's approvals, Stop, the usual checkpoints (Undo) and the usage ledger.

**When Auto uses it.** Only where it measured better: it must solve at least as many tasks as meshpool code on the same tasks and model, and cost at most 1.5x as much per solved task (`engines` in `app/defaults/routing.json`). Measured on 30 Nov 2026 on DeepSeek V4.1 Flash, 14 tasks of the v2 eval (8 multi-file, 6 refactoring), one run each, graded by code (`testkit/loop/bench.py --arms profile:c171,openhands`):

| Engine | Solved | Cost per solved task | Time per solved task |
|---|---|---|---|
| meshpool code (profile c171) | 10 of 14 | $0.0038 | 33 s |
| OpenHands | 13 of 14 | $0.0069 | 47 s |

OpenHands solved more (too few tasks to call it beyond chance) at 1.82x the cost per solved task, over the 1.5x limit, so Auto does not send work to it yet. Turning it on is one line in the table (`"route": true`) once a larger run passes the rule. Its one miss was the endpoint refusing a request ("The request was rejected as invalid"), not a wrong answer.

**Long tasks in meshpool's own agent, after OpenHands.** Two of OpenHands' long-task mechanisms now run automatically in meshpool code and work, with no setting: its stuck patterns (a web, MCP or sub-agent call that returned the same thing 3 times, failed 3 times, or took turns with another call 3 times with the same results is refused with the reason; replayed against 0.0.24 those loops ran 10 times out of 10, now 3, 3 and 6) and its rolling condenser (each handoff note is written from the previous note in full and keeps the plan with its ids and statuses, the code state and the tests; files changed and commands run count from the start of the task; a failed summary is retried on a smaller log and never drops the previous one). `MH_STUCK_PATTERNS=0` turns the stuck patterns off.

How the engine is wired:

- **Model and key:** its ACP server reads only its settings file, so meshpool writes one per chat (`<data folder>/openhands/chats/<chat>/agent_settings.json`, `OPENHANDS_PERSISTENCE_DIR`). The file names a LiteLLM model (`openai/<model>` on the key endpoint, the Azure relay or the ChatGPT relay; `anthropic/<model>` on an Anthropic-style endpoint) and the summarizing condenser for long tasks. The key stays in the environment (`OPENAI_API_KEY` or `ANTHROPIC_API_KEY`), never in the file. A new model or effort in the chat restarts OpenHands on the next message and reopens the same session.
- **Approvals:** OpenHands runs in its always-ask mode whatever the meshpool setting, and asks once for the actions it is about to run. meshpool reads those actions from the tool calls OpenHands announced and applies Ask, Accept edits, Full access and Plan to them like any other agent: reads and to-do lists never ask, edits are let through in Accept edits, commands get the usual command card. OpenHands' own "Always proceed" is kept by meshpool (it is sent to OpenHands as a plain yes), and its risk-based option is not offered.
- **Helpers:** meshpool's MCP servers (web, browser, assistant, office and yours) are passed in `session/new`, as for the other agents.
- **Launcher** (`harnesses/openhands_launch.py`): puts meshpool's PATH back (uvx puts OpenHands' own Python first, so the agent's `python` and `pytest` were not the user's), uses the plain terminal instead of tmux (tmux's server outlived the agent), ends itself and its commands when meshpool is gone, and passes an MCP argument named `kind` under another name (OpenHands cannot hold it, and the whole turn failed on meshpool's `slide_layouts` tool).
- **Usage:** OpenHands sends no usage with its answer; meshpool counts each prompt from the running token totals it reports on every update.
- **Idle and shutdown:** an idle OpenHands is parked like the other agents and reopens its session with `session/load`.

## ChatGPT subscription for Meshpool's own agents

A `chatgpt:` model sends Meshpool Code, Meshpool Work and the engines to `app/meshpool_harness/core/chatgpt.py`. It works like the open-source agents that offer "Sign in with ChatGPT" (Codex CLI, OpenCode, Hermes Agent):

- **Endpoint:** `POST https://chatgpt.com/backend-api/codex/responses`. It uses the Responses API with `stream: true` and `store: false`. System messages go into `instructions`. Output limits and temperature are not sent.
- **Headers:**
  - `Authorization: Bearer <access_token>`.
  - `ChatGPT-Account-ID`, read from the token's claims.
  - `originator: meshpool` and `User-Agent: Meshpool/<version>`. OpenAI asks third-party agents to name themselves.
- **Token refresh:**
  - The access token is refreshed shortly before it expires, and once after a 401, at `https://auth.openai.com/oauth/token`.
  - Refresh tokens are single-use and shared with the Codex CLI. So the refresh runs under a file lock, re-reads `auth.json` first, and keeps a token another program has already refreshed.
  - The new tokens are written back to `auth.json`, so Codex keeps working.
- **Models:** the list comes from the plan's Codex model list, `GET /models?client_version=0.169.0`. The endpoint needs a version in Codex's format, and it only lists models for clients at or above each model's minimum Codex version. With Meshpool's own version, 0.1.0, it returns no models. So Meshpool sends the Codex release whose request format it matches, and still names itself as Meshpool. The default model is the one chosen in the picker if the plan still offers it, otherwise the first model the plan lists.
- **Usage limit:** when the plan's limit is used up, ChatGPT answers 429 `usage_limit_reached` with the reset time. Meshpool shows "Usage limit reached on ChatGPT Go. It resets in 11 days, on 25 Nov. Pick another provider in the model menu" in the chat and under the ChatGPT tab. It does not retry, because a plan limit resets in hours or days, not seconds. The relay answers Pi and Hermes with 429 `insufficient_quota`, which OpenAI-style clients don't retry.
- **Checked live (14 Nov 2026, ChatGPT Go plan, limit used up):** the model list loaded (gpt-6-luna, gpt-5.6-terra, gpt-5.6-luna), and the usage-limit message appeared in Meshpool Code within a second. A forced token refresh wrote the new tokens back to `auth.json`, and the Codex CLI still reported "Logged in using ChatGPT". A full reply, a tool call and Pi through the relay could not be checked live because the plan had no usage left. They are covered by the mock tests and the real-Pi run.

### The local relay for Pi and Hermes

Pi and Hermes speak OpenAI-style chat completions, so they reach the ChatGPT sign-in through a local relay (`app/meshpool_harness/core/chatgpt_relay.py`). The relay runs inside the Meshpool process:

- **Address:** an OpenAI-compatible server on `127.0.0.1`, on a random port, with `/v1/chat/completions` (streamed or not, tools included) and `/v1/models`.
- **Access:** each request needs a random bearer token made per Meshpool process. Meshpool hands the address and token to the agents it starts: Pi through its `models.json` and environment, Hermes through its config.
- **Inside:** the relay forwards each request to `core/chatgpt.py`, so it uses the same wire, headers and token refresh as Meshpool's own agents.

Pi and Hermes never see the ChatGPT token. Meshpool stays the only program that refreshes it, which matters because refresh tokens are single-use: two programs refreshing one sign-in log each other out. The relay stops with the Meshpool process.

Tested with a real Pi 1.5.2 in RPC mode against a mock ChatGPT endpoint: text streamed, and a tool call went from ChatGPT to Pi and its result came back. The relay itself is tested in `tests/test_chatgpt_wire.py`. Hermes is covered only by a test that checks the config Meshpool writes for it.

**Terms.** OpenAI allows this sign-in route for local and open-source apps that run on the user's own computer, and has never allowed it for hosted or commercial services. OpenAI recommends its official [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) program, which registers the app as its own client and calls `api.openai.com/v1/responses`. Meshpool should move to that once it is registered.

Meshpool turns off Hermes's `auth.adopt_external_logins`, so Hermes never borrows another app's sign-in.

## Azure OpenAI, and other key styles

Settings, **Models and providers** takes any endpoint, any key shape and any header.

**Azure OpenAI and Foundry**
- **Address:** use `https://NAME.openai.azure.com`, `https://NAME.cognitiveservices.azure.com` or `https://NAME.services.ai.azure.com`. You can also paste one of these forms:
  - `…/openai/deployments/DEPLOYMENT`, which fixes the deployment.
  - `…/openai/v1`, the v1 route, which needs no api-version.
  - `…/models`, the Foundry model-inference route.
  - A full `…/chat/completions?api-version=…` URL; Meshpool keeps the path and the version.
- **Model:** type your **deployment name** as the model (Azure AI Foundry, Deployments), not the base model name. Azure does not list deployments, so the model box is a text field.
- **Key:** a 32-character key from the resource's **Keys and Endpoint** page is sent as the `api-key` header. An Entra access token (it starts with `eyJ`) is sent as `Authorization: Bearer`.
- **Version:** every request carries `?api-version=`. The default is `2024-10-21` (GA). Change it in the Azure api-version field, in `MESHPOOL_AZURE_API_VERSION`, or by pasting a URL that contains `api-version=`.
- **Request shape:** requests go to `/openai/deployments/<deployment>/chat/completions` and send `max_completion_tokens` (streaming and tool calls work as on OpenAI).
- **Test connection:** with a deployment, Meshpool makes a real 1-token chat call, because Azure often has no usable model list. Without one, it checks the key on a read-only route and asks for the deployment name.

**Any key shape.** Keys are kept as you paste them. Meshpool only removes surrounding quotes, a leading `Bearer `, `Token ` or `api-key:`, and line breaks or zero-width characters. Dashes, dots, `=`, `_` and any prefix (or none) are fine, and so are JWTs.

**Header and scheme.** Settings, **Key header and Azure options** (`MH_AUTH_HEADER`, `MH_AUTH_SCHEME`) sets which header carries the key:

| Header | Scheme | Sent as |
|---|---|---|
| automatic (default) | automatic | `Authorization: Bearer <key>`; `api-key` on Azure; `x-api-key` plus `anthropic-version` on Anthropic-style endpoints |
| `api-key`, `x-api-key` or any name | raw | the key alone |
| `Authorization` | bearer, token or basic | `Bearer <key>`, `Token <key>` or `Basic base64(user:password)` |

A local or LAN server (localhost, 127.x, 10.x, 192.168.x, 172.16-31.x, `*.local`, a bare host name) may be used with no key; then no auth header is sent.

**Errors name the problem:** 401 means the key was rejected (on Azure, a key from another resource also gives 401); 403 means the key is valid but not allowed (networking or role); 404 `DeploymentNotFound` means a wrong deployment name; 404 `Resource not found` on Azure points at the api-version or address; 400 "API version not supported" names the version.

Tests: `app/tests/test_fix_keys_a.py` and `test_fix_keys_b.py` run each style against a fake local server and assert the path, query and headers.

## Tests

- `app/tests/test_providers.py` covers:
  - model prefixes;
  - which agents run on which provider;
  - the agent switching that follows from the chat's model;
  - sign-in-only models never reaching Meshpool's own loop.
- `app/tests/test_chatgpt_wire.py` runs the ChatGPT wire against a local mock.

## Older settings

Old chats and settings may name agents that are gone: `chatgpt-subscription` opens Codex, and `claude-subscription`, `claude-code` and `gemini-cli` open Meshpool Code.

## Model capabilities (how to add a model)

Every cost and compatibility choice reads one object, `ModelCaps` (`app/meshpool_harness/core/modelcaps.py`), resolved per
endpoint and model. No code asks whether a model is "GPT" or "DeepSeek".

| Field | Values | Used for |
|---|---|---|
| `wire` | `chat`, `responses`, `messages` | which API the request speaks (Anthropic hosts use `messages`) |
| `reasoning`, `efforts` | `none`, `effort` and the accepted values | `reasoning_effort` is sent explicitly: lowest for quick chat, middle for work, never the provider default |
| `cache`, `cache_hints` | `auto`, `explicit`, `none`; hints yes/no | `explicit` adds `cache_control` breakpoints (system, tools, last turn); `auto` relies on a stable prefix; `prompt_cache_key` and `user` go only where `cache_hints` is true |
| `window`, `max_output` | tokens | context fitting (core/context.py) and output limits |
| `parallel_tools`, `reliability` | bool, `high`/`medium`/`low` | how many tool calls per step and how much guidance |
| `usage_cached`, `usage_reasoning` | bool | learned from replies: whether cached and reasoning tokens are reported |

Order of precedence for each field: your override, then what the endpoint's replies taught, then the kind of endpoint
(its host), then the name table, then conservative defaults (chat completions, no reasoning parameter, no cache fields).

- **Override one model**: set `MH_CAPS='{"reasoning":"effort","efforts":["low","medium","high"],"cache":"auto"}'`, or put a
  `caps:` mapping in the model's profile (`app/profiles/*.yaml`). `MH_REASONING_EFFORT` (`low`, `medium`, `high`, `off`) and
  `MH_WIRE` (`chat`, `responses`) override single fields.
- **Add a family**: add a row to `app/defaults/model_hints.json` (or `model_hints.json` in your data folder): a `match`
  regular expression plus the fields it sets.
- **Unknown models** get the safe defaults: nothing a strict server could refuse is sent. A field the server rejects with
  HTTP 400 is dropped, the request is retried, and the field is remembered for that model for the rest of the run.
- Reasoning tokens are part of `completion_tokens` (OpenAI, Azure) or `output_tokens` (Responses, Anthropic), so cost and
  `MH_BUDGET_USD` count them without a separate field.
