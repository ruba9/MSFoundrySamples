# Genesys Cloud **Mock (Mimic)** + Azure AI Foundry Voice Agent — Integration Guide

> **Pattern: In-process Genesys mimic + Foundry Realtime API** — No real Genesys org required. A local FastAPI service (`mock/genesys_mock.py`) mimics just enough of the Genesys Cloud Platform API (OAuth client-credentials + Conversations Callbacks + Routing Queues) so the whole voice agent can be exercised end-to-end. Voice is captured in the browser and streamed to Foundry `gpt-realtime`; escalations create a **callback case** against the mock. Swap one env var to go live with real Genesys — no code changes.

---

## When to use the mock

| Use the mock when… | Use real Genesys when… |
|---|---|
| Developing / demoing locally | Handling real customer calls |
| Running the automated E2E test | Routing to live human agents |
| You have no Genesys org or AudioHook license | You have a Genesys Cloud CX org + queues |
| CI pipelines (no external dependency) | Production escalation to a queue |

The client (`app/genesys.py`) speaks the **real** Genesys Platform API shape. The mock (`mock/genesys_mock.py`) answers those same requests in-memory, so the code path you test locally is the code path that runs in production.

---

## Official Documentation

### Microsoft
| Resource | Link |
|----------|------|
| GPT Realtime API (Speech & Audio) | https://learn.microsoft.com/en-us/azure/ai-services/openai/how-to/realtime-audio |
| Realtime API via WebSocket | https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/realtime-audio-websockets |
| Foundry Agent Service Overview | https://learn.microsoft.com/en-us/azure/foundry/agents/overview |
| Foundry SDK Overview (Python) | https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/sdk-overview?pivots=programming-language-python |
| Authenticate to Azure AI (Entra ID) | https://learn.microsoft.com/en-us/azure/ai-services/authentication |
| Grounding with Bing | https://learn.microsoft.com/en-us/azure/ai-foundry/agents/how-to/tools/bing-grounding |

### Genesys (for the real endpoints the mock mimics)
| Resource | Link |
|----------|------|
| Platform API — OAuth client credentials | https://developer.genesys.cloud/authorization/platform-auth/use-client-credentials |
| Create callback (Conversations) | https://developer.genesys.cloud/devapps/api-explorer#post-api-v2-conversations-callbacks |
| Routing Queues | https://developer.genesys.cloud/devapps/api-explorer#get-api-v2-routing-queues--queueId- |
| AWS/Cloud region hostnames | https://developer.genesys.cloud/platform/api/ |

---

## Architecture

### How It Works

The browser captures microphone audio and streams it over a WebSocket to the FastAPI **bridge** (`app/main.py` → `/ws` → `app/realtime_bridge.py`). The bridge relays audio to **Foundry Realtime API**, which does STT + reasoning + TTS. When the model decides to escalate, it calls the `create_support_case` tool, which posts a **callback** to the Genesys endpoint — here served by the **local mimic** instead of a real org.

```mermaid
graph LR
    subgraph "Browser"
        A["🎙️ Mic + Chat UI<br/>(static/)"]
    end

    subgraph "Voice Agent (FastAPI)"
        B["/ws bridge<br/>realtime_bridge.py"]
        T["Tools<br/>tools.py"]
    end

    subgraph "Azure AI Foundry"
        E["Realtime API<br/>(gpt-realtime)"]
    end

    subgraph "Escalation"
        G["Genesys Client<br/>genesys.py"]
        M["🧪 Genesys MOCK<br/>genesys_mock.py<br/>127.0.0.1:8081"]
    end

    A -->|"PCM16 audio<br/>WebSocket"| B
    B -->|"input_audio_buffer.append"| E
    E -->|"response.audio.delta"| B
    B -->|"audio"| A
    E -->|"create_support_case"| T --> G
    G -->|"OAuth + POST callback"| M

    style A fill:#4a90d9,color:#fff
    style B fill:#0078d4,color:#fff
    style T fill:#0078d4,color:#fff
    style E fill:#5c2d91,color:#fff
    style G fill:#ff6b35,color:#fff
    style M fill:#107c10,color:#fff
```

### Escalation Message Flow (mock)

```mermaid
sequenceDiagram
    participant User as 🎙️ Caller (browser)
    participant Bridge as /ws bridge
    participant Foundry as Foundry Realtime API<br/>(gpt-realtime)
    participant Client as Genesys Client<br/>(genesys.py)
    participant Mock as 🧪 Genesys Mock<br/>(127.0.0.1:8081)

    User->>Bridge: "I need a human, my VPN is down"
    Bridge->>Foundry: input_audio_buffer.append
    Note over Foundry: Reasons → decides to escalate
    Foundry-->>Bridge: function_call: create_support_case
    Bridge->>Client: create_support_case(summary, name, priority)
    Client->>Mock: POST /oauth/token (Basic client:secret)
    Mock-->>Client: { access_token: "mock-access-token" }
    Client->>Mock: POST /api/v2/conversations/callbacks (Bearer)
    Mock-->>Client: { conversation.id, status: "scheduled" }
    Client-->>Bridge: { case_id, queue_id, status }
    Bridge->>Foundry: function_call_output (case details)
    Foundry-->>Bridge: response.audio.delta ("I've created case …")
    Bridge-->>User: 🔊 "I've opened a case, an agent will call you back"
```

### What the mock implements

| Real Genesys endpoint | Mock behavior (`genesys_mock.py`) |
|---|---|
| `POST /oauth/token` | Validates a Basic auth header, returns a fixed `mock-access-token` (1h TTL) |
| `POST /api/v2/conversations/callbacks` | Records a callback case in memory, returns a `conversation.id` |
| `GET /api/v2/routing/queues/{id}` | Returns a stub queue (`Support Queue`, 8 members) |
| `GET /api/v2/mock/cases` | **Test-only** helper — lists all recorded cases |

> The mock stores cases in an in-memory dict (`CASES`), so restarting it clears state. That is intentional — it keeps E2E runs deterministic.

---

## Prerequisites

### Azure (still required — the voice/LLM half is real)
- [ ] Azure subscription
- [ ] Azure AI Foundry project with `gpt-realtime` deployed
- [ ] `text-embedding-3-small` deployed (multilingual KB)
- [ ] Signed in with `az login` (the resource uses Entra ID; key auth is disabled)
- [ ] Roles on the resource: **Cognitive Services OpenAI User** + **Cognitive Services User**

### Genesys
- [ ] **Nothing.** No org, no license, no DID. The mock replaces all of it.

### Development
- [ ] Python 3.10+
- [ ] `pip install -r requirements.txt`

---

## Step 1: Configure environment

Copy the example and fill in the Azure values. Leave the Genesys values pointing at the mock.

```powershell
Copy-Item .env.example .env
```

`.env` (mock defaults shown — these are the built-in defaults from `app/config.py`):

```
# Azure — real
AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com
AZURE_OPENAI_API_VERSION=2025-04-01-preview
REALTIME_DEPLOYMENT=gpt-realtime
EMBEDDING_DEPLOYMENT=text-embedding-3-small
FOUNDRY_PROJECT_ENDPOINT=https://<your-project>.services.ai.azure.com/api/projects/<project>

# Genesys — MOCK (no real endpoint)
GENESYS_BASE_URL=http://127.0.0.1:8081
GENESYS_CLIENT_ID=mock-client-id
GENESYS_CLIENT_SECRET=mock-client-secret
GENESYS_QUEUE_ID=support-queue-1
```

> `GENESYS_CLIENT_ID` / `GENESYS_CLIENT_SECRET` can be **any** non-empty string for the mock — it only checks that a Basic auth header is present, not the values.

---

## Step 2: Start the Genesys mock

Open a terminal from the project root:

```powershell
uvicorn mock.genesys_mock:app --host 127.0.0.1 --port 8081
```

Verify it is alive:

```powershell
# OAuth (Basic header required)
$basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("mock-client-id:mock-client-secret"))
Invoke-RestMethod -Method Post http://127.0.0.1:8081/oauth/token -Headers @{ Authorization = "Basic $basic" }

# Cases (should start empty)
Invoke-RestMethod http://127.0.0.1:8081/api/v2/mock/cases
```

---

## Step 3: Start the voice agent

Second terminal:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Health checks:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/healthz
Invoke-RestMethod http://127.0.0.1:8080/api/genesys/health   # genesys_reachable: true (hits the mock)
```

Open <http://127.0.0.1:8080>, click **Start call**, allow the mic, and speak in English or Arabic. Ask for a human (e.g. *"please transfer me to an agent"*) to trigger an escalation.

---

## Step 4: Verify an escalation landed in the mock

After asking the agent to escalate, list the recorded cases:

```powershell
Invoke-RestMethod http://127.0.0.1:8081/api/v2/mock/cases | ConvertTo-Json -Depth 5
```

You should see a case with your `summary`, `priority`, `language`, and `source: "genysis-voice-agent"`.

You can also create one directly to confirm the path without voice:

```powershell
$basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("mock-client-id:mock-client-secret"))
$token = (Invoke-RestMethod -Method Post http://127.0.0.1:8081/oauth/token -Headers @{ Authorization = "Basic $basic" }).access_token
$body = @{ queueId = "support-queue-1"; callbackUserName = "Test User"; callbackNumbers = @("+10000000000"); data = @{ summary = "VPN down, error 809"; priority = "high"; language = "en" } } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8081/api/v2/conversations/callbacks -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body $body
```

---

## Step 5: Run the automated end-to-end test

The E2E harness starts the mock **in-process** (you do not need Step 2 running), then validates KB search, a real `create_support_case` → mock recording, and a live `gpt-realtime` conversation that reasons and escalates.

```powershell
python scripts/e2e_test.py
```

Expected: `KB English search`, `KB Arabic search`, `Genesys escalation creates a case`, and the realtime conversation checks all report **PASS**. (Requires `az login`; Bing web search is optional.)

---

## Going live with real Genesys Cloud

No code changes — swap the four env vars and restart:

```
GENESYS_BASE_URL=https://api.<region>.pure.cloud     # e.g. api.mypurecloud.com
GENESYS_CLIENT_ID=<oauth client id>
GENESYS_CLIENT_SECRET=<oauth client secret>
GENESYS_QUEUE_ID=<routing queue id>
```

Because `app/genesys.py` already uses OAuth **client-credentials** against the standard `/oauth/token`, `/api/v2/conversations/callbacks`, and `/api/v2/routing/queues` endpoints, the same requests that hit the mock now hit your real org. For a real **voice telephony** path (caller dials a DID instead of using the browser), see the AudioHook-based guide on the `architecture` branch.

```mermaid
graph LR
    C["Genesys Client<br/>genesys.py"]
    C -->|"GENESYS_BASE_URL=127.0.0.1:8081"| M["🧪 Mock"]
    C -->|"GENESYS_BASE_URL=api.*.pure.cloud"| R["☁️ Real Genesys Cloud"]
    style M fill:#107c10,color:#fff
    style R fill:#ff6b35,color:#fff
```

---

## Security notes (mock vs. real)

| Layer | Mock (local dev) | Real Genesys |
|-------|------------------|--------------|
| Genesys auth | Basic header presence only; fixed token | Real OAuth client-credentials; rotate secrets |
| Transport | `http://127.0.0.1` (loopback) | **HTTPS/TLS 1.2+** only |
| Secrets | Any placeholder in `.env` (gitignored) | Store in Key Vault / App Service settings |
| Azure AI | `DefaultAzureCredential` (Entra ID) — same in both | `DefaultAzureCredential` (Managed Identity in prod) |

> `.env` is gitignored — never commit real Genesys or Azure secrets. The mock deliberately accepts placeholder credentials so no real secrets are needed for local work.

---

## Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| `genesys_reachable: false` on `/api/genesys/health` | Mock not running | Start `uvicorn mock.genesys_mock:app --port 8081` |
| `401 missing basic credentials` from mock | No Basic header on `/oauth/token` | Send `Authorization: Basic <base64(id:secret)>` |
| `401 invalid token` on callbacks | Wrong/missing Bearer token | Use the `access_token` returned by `/oauth/token` |
| Escalation "succeeds" but no case listed | Different mock process (E2E uses in-process) | Query the same instance you posted to |
| Connection refused to `:8081` | `GENESYS_BASE_URL` mismatch | Ensure `.env` points at `http://127.0.0.1:8081` |
| 401 from Foundry realtime | Not signed in / missing role | `az login`; grant **Cognitive Services OpenAI User** |
| Cases disappear after restart | Mock stores in memory by design | Expected — restart clears `CASES` |

---

## Mock parity checklist (before switching to real Genesys)

- [ ] `create_support_case` returns a real `conversation.id` from the mock
- [ ] `/api/v2/mock/cases` shows the expected `summary`, `priority`, `language`
- [ ] `python scripts/e2e_test.py` passes end-to-end
- [ ] Voice escalation works in the browser UI (EN + AR)
- [ ] `.env` Genesys values isolated (only `GENESYS_*` change to go live)
- [ ] Real org: OAuth client created with callback + routing scopes
- [ ] Real org: `GENESYS_QUEUE_ID` points at an actual routing queue
- [ ] Real org: `GENESYS_BASE_URL` uses the correct regional hostname over HTTPS
