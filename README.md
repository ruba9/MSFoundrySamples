# Genysis — Voice Ticketing Agent

A bilingual (English + Arabic) **voice + text** support agent built on **Azure AI Foundry**
`gpt-realtime`. It reasons over a multilingual knowledge base, searches the web with
**Grounding with Bing**, and escalates to a human through **Genesys Cloud** (with a built-in
mock for end-to-end testing).

```
Browser (mic + chat)  ⇄  FastAPI /ws bridge  ⇄  Azure gpt-realtime
                                    │
                     ┌──────────────┼───────────────┐
              search_knowledge_base   web_search   create_support_case
                (EN/AR vectors)     (Bing grounding)   (Genesys Cloud)
```

## What was provisioned (Foundry project `GenysisAgent-default-proj`)

| Resource | Value |
|---|---|
| Realtime model | `gpt-realtime` (2025-08-28, GlobalStandard) |
| Embeddings | `text-embedding-3-small` (multilingual KB) |
| Web search | Grounding with Bing resource `genysis-bing-grounding` + project connection `bing-grounding` |
| Region | Sweden Central |

## Project layout

| Path | Purpose |
|---|---|
| `app/main.py` | FastAPI app, `/ws`, `/healthz` |
| `app/realtime_bridge.py` | Browser ⇄ Azure realtime bridge + tool loop |
| `app/kb.py` | EN/AR knowledge base with vector search |
| `app/tools.py` | Tool schemas + dispatch |
| `app/bing_search.py` | Grounding-with-Bing web search |
| `app/genesys.py` | Genesys Cloud client |
| `mock/genesys_mock.py` | Genesys Cloud **mimic** for E2E testing |
| `kb/articles.json` | Starter bilingual KB (edit/replace freely) |
| `static/` | Web UI (mic capture, chat, playback) |
| `scripts/e2e_test.py` | Automated end-to-end test |
| `infra/bing_grounding.bicep` | Bing grounding + connection IaC |

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
az login    # the resource uses Microsoft Entra ID auth (key auth is disabled)
```

The `GenysisAgent` resource has key-based auth disabled, so the app authenticates with
`DefaultAzureCredential`. Your signed-in identity was granted **Cognitive Services OpenAI
User** + **Cognitive Services User** on the resource; a managed identity works the same way
in production.

## Run

Open **two terminals** (both from the project root):

```powershell
# 1) Genesys Cloud mock (mimic)
uvicorn mock.genesys_mock:app --host 127.0.0.1 --port 8081

# 2) The voice agent
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Then open <http://127.0.0.1:8080>, click **Start call**, allow the microphone, and speak in
English or Arabic. You can also type in the box. Watch **Agent activity** to see the KB /
Bing / Genesys tool calls in real time.

## End-to-end test

Runs the mock in-process and validates KB search, Genesys escalation, and a live
`gpt-realtime` conversation that reasons, searches the KB, and escalates:

```powershell
python scripts/e2e_test.py
```

## Going live with real Genesys Cloud

Edit `.env`:

```
GENESYS_BASE_URL=https://api.<region>.pure.cloud   # e.g. api.mypurecloud.com
GENESYS_CLIENT_ID=<oauth client id>
GENESYS_CLIENT_SECRET=<oauth client secret>
GENESYS_QUEUE_ID=<routing queue id>
```

The client uses OAuth **client-credentials** and the standard
`/api/v2/conversations/callbacks` + `/api/v2/routing/queues` endpoints, so no code changes
are needed — only the base URL and credentials.

## Notes

- All Azure AI calls (realtime, embeddings, Bing grounding) use `DefaultAzureCredential`
  over Microsoft Entra ID — run `az login`. Bing grounding degrades gracefully to KB-only
  answers if the connection is unavailable.
- Audio is PCM16 mono @ 24 kHz both directions; barge-in (interrupting the agent) is handled.
