# Genesys Cloud CX + Azure AI Foundry Voice Agent — Integration Guide

> **Pattern: AudioHook + Foundry Realtime API** — Audio streams directly from Genesys to Foundry. Foundry handles speech recognition, reasoning, and voice synthesis natively. ~300ms first-byte latency.

---

## Official Documentation

### Microsoft
| Resource | Link |
|----------|------|
| GPT Realtime API (Speech & Audio) | https://learn.microsoft.com/en-us/azure/ai-services/openai/how-to/realtime-audio |
| Realtime API via WebSocket | https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/realtime-audio-websockets |
| Foundry Agent Service Overview | https://learn.microsoft.com/en-us/azure/foundry/agents/overview |
| Foundry SDK Overview (Python) | https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/sdk-overview?pivots=programming-language-python |
| Managed Identity for App Service | https://learn.microsoft.com/en-us/azure/app-service/overview-managed-identity |
| RAG + Voice Sample (GitHub) | https://github.com/Azure-Samples/aisearch-openai-rag-audio |

### Genesys
| Resource | Link |
|----------|------|
| AudioHook Protocol Specification | https://developer.genesys.cloud/devapps/audiohook |
| AudioHook Session Walkthrough | https://developer.genesys.cloud/devapps/audiohook/session-walkthrough |
| AudioHook Protocol Reference | https://developer.genesys.cloud/devapps/audiohook/protocol-reference |
| AudioHook Security | https://developer.genesys.cloud/devapps/audiohook/security |
| Genesys Architect (Call Flow Designer) | https://help.genesys.cloud/articles/about-architect/ |
| Genesys Cloud Public IP Addresses | https://help.genesys.cloud/articles/public-ip-addresses/ |

---

## Architecture

### How It Works

Genesys streams raw call audio over WebSocket to an **Audio Bridge** (your middleware), which forwards it to the **Foundry Realtime API**. Foundry handles everything — speech-to-text, LLM reasoning, and text-to-speech — then streams the agent's voice response back through the same path. No separate ASR or TTS services needed.

```mermaid
graph LR
    subgraph "Caller"
        A["📞 Phone Call"]
    end

    subgraph "Genesys Cloud CX"
        B["Architect<br/>Call Flow"] --> C["AudioHook<br/>Integration"]
    end

    subgraph "Azure"
        D["Audio Bridge<br/>(App Service)"]
    end

    subgraph "Azure AI Foundry"
        E["Realtime API"] --> F["Whisper STT"]
        F --> G["gpt-realtime LLM"]
        G --> H["Neural TTS<br/>(alloy voice)"]
    end

    A -->|"voice"| B
    C -->|"PCM16 audio<br/>WebSocket"| D
    D -->|"PCM16 audio<br/>WebSocket"| E
    H -->|"audio stream"| D
    D -->|"audio stream"| C
    C -->|"voice"| A

    style A fill:#4a90d9,color:#fff
    style B fill:#ff6b35,color:#fff
    style C fill:#ff6b35,color:#fff
    style D fill:#0078d4,color:#fff
    style E fill:#5c2d91,color:#fff
    style F fill:#5c2d91,color:#fff
    style G fill:#5c2d91,color:#fff
    style H fill:#5c2d91,color:#fff
```

### Message Flow

```mermaid
sequenceDiagram
    participant Caller as 📞 Caller
    participant Genesys as Genesys Cloud<br/>(AudioHook)
    participant Bridge as Audio Bridge<br/>(Azure App Service)
    participant Foundry as Foundry Realtime API<br/>(gpt-realtime)

    Note over Genesys,Bridge: 1. Call arrives, Architect flow triggers AudioHook
    Genesys->>Bridge: WebSocket connect (wss://)
    Bridge->>Foundry: WebSocket connect (wss://)
    Bridge->>Foundry: session.update (instructions, voice, VAD config)
    Foundry-->>Bridge: session.updated ✓

    Caller->>Genesys: Speaks: "My VPN isn't working"
    Genesys->>Bridge: Audio stream (PCM16 24kHz)
    Bridge->>Foundry: input_audio_buffer.append

    Note over Foundry: Server VAD detects end of speech
    Note over Foundry: Whisper STT → gpt-realtime → Neural TTS
    Note over Foundry: ~300ms to first audio byte

    Foundry-->>Bridge: response.audio.delta (streaming audio)
    Bridge-->>Genesys: Audio stream back (PCM16)
    Genesys-->>Caller: Hears: "Let me help troubleshoot your VPN..."

    Note over Caller,Foundry: Full-duplex — caller can interrupt at any time
```

### Production Deployment

```mermaid
graph TB
    subgraph "Genesys Cloud CX"
        GC["Genesys Cloud"]
    end

    subgraph "Azure"
        subgraph "Network Security"
            FW["IP Allowlist<br/>(Genesys IPs)"]
            TLS["WSS / TLS 1.2+"]
        end

        subgraph "Compute"
            APP["App Service<br/>(Audio Bridge)<br/>WebSockets enabled"]
        end

        subgraph "Identity"
            MI["Managed Identity"]
            RBAC["RBAC: Cognitive Services<br/>OpenAI User"]
        end

        subgraph "AI Services"
            RT["Foundry Realtime API<br/>(gpt-realtime)"]
        end

        subgraph "Monitoring"
            AI["Application Insights"]
            TRACE["Foundry Traces"]
        end
    end

    GC -->|"wss://"| FW --> TLS --> APP
    APP --> MI --> RBAC --> RT
    APP -.-> AI
    RT -.-> TRACE

    style GC fill:#ff6b35,color:#fff
    style FW fill:#d13438,color:#fff
    style TLS fill:#d13438,color:#fff
    style APP fill:#0078d4,color:#fff
    style MI fill:#107c10,color:#fff
    style RBAC fill:#107c10,color:#fff
    style RT fill:#5c2d91,color:#fff
    style AI fill:#008272,color:#fff
    style TRACE fill:#008272,color:#fff
```

---

## Prerequisites

### Azure Access & Permissions
- [ ] Azure subscription (Pay-as-you-go or Enterprise)
- [ ] **Owner** or **Contributor** role on the resource group
- [ ] **Cognitive Services OpenAI User** role assigned to your account (for local dev)
- [ ] Access granted to Azure OpenAI Service (apply at https://aka.ms/oai/access if not yet approved)
- [ ] Azure AI Foundry project created ([Create resources](https://learn.microsoft.com/en-us/azure/foundry/tutorials/quickstart-create-foundry-resources))
- [ ] `gpt-realtime` or `gpt-realtime-2` model deployed in your project
- [ ] Region that supports realtime models (East US 2, Sweden Central, West US 3 — check [region availability](https://learn.microsoft.com/en-us/azure/ai-services/openai/concepts/models#model-summary-table-and-region-availability))

### Azure Resources (Deployment)
- [ ] **Azure App Service** (B1 plan or higher — Free/Shared don't support WebSockets)
  - WebSockets enabled
  - Python 3.11 runtime
  - System-assigned Managed Identity enabled
- [ ] **Azure RBAC** role assignment: Managed Identity → `Cognitive Services OpenAI User` on the AI Services resource
- [ ] (Optional) **Application Insights** for monitoring
- [ ] (Optional) **Azure Key Vault** for secret management

### Genesys Cloud CX
- [ ] Genesys Cloud CX organization — **CX3 license or higher** (required for bot/AI features)
- [ ] **AudioHook add-on license** — contact your Genesys account team to enable
- [ ] Admin role: **Master Admin** or **Integrations Admin** (to configure AudioHook)
- [ ] Architect role: **Architect Admin** (to create/edit call flows)
- [ ] Telephony: at least one **DID phone number** provisioned and available
- [ ] Network: outbound WebSocket connections allowed from Genesys to your Azure App Service (port 443)

### Genesys AudioHook Requirements
- [ ] AudioHook feature enabled on your org (Genesys support must activate this)
- [ ] Your Azure App Service must be publicly reachable via `wss://` (TLS required)
- [ ] Shared secret or API key for authentication between Genesys and your bridge
- [ ] Genesys egress IPs allowlisted if using App Service access restrictions (see [public IPs](https://help.genesys.cloud/articles/public-ip-addresses/))

### Local Development
- [ ] Python 3.10 or higher
- [ ] Azure CLI installed and logged in (`az login`)
- [ ] Dependencies installed:
  ```bash
  pip install fastapi uvicorn aiohttp azure-identity python-dotenv
  ```
- [ ] Microphone access (for testing the Genesys Mimic demo locally)
- [ ] Chrome or Edge browser (best Web Audio API support)

### Accounts & Credentials Checklist

| Item | Where to get it | Used by |
|------|----------------|---------|
| Azure subscription ID | Azure Portal → Subscriptions | `az` commands |
| AI Services endpoint | Foundry Portal → Project → Overview | Audio Bridge config |
| `gpt-realtime` deployment name | Foundry Portal → Models + endpoints | Audio Bridge config |
| Genesys Cloud org URL | `https://apps.<region>.pure.cloud` | Admin portal |
| Genesys Admin credentials | Your org's admin account | Integration setup |
| AudioHook shared secret | You generate this | Both Genesys config and bridge |
| DID phone number | Genesys Admin → Telephony → Numbers | Architect call flow |

---

## Step 1: Deploy `gpt-realtime` Model in Foundry

> **Docs**: [Deploy a model for real-time audio](https://learn.microsoft.com/en-us/azure/ai-services/openai/how-to/realtime-audio#deploy-a-model-for-real-time-audio)

1. Go to [Azure AI Foundry portal](https://ai.azure.com)
2. Open your project → **Models + endpoints** → **Deploy model** → **Deploy base model**
3. Search `gpt-realtime` → select → **Deploy**
4. Note your:
   - **Endpoint**: `https://<your-resource>.openai.azure.com`
   - **Deployment name**: e.g. `gpt-realtime`

**Available models:**
| Model | Notes |
|-------|-------|
| `gpt-realtime` | GA, recommended |
| `gpt-realtime-mini` | Lower cost, slightly less capable |
| `gpt-realtime-2` | Latest, best quality |

---

## Step 2: Build the Audio Bridge

> **Docs**: [Realtime API via WebSocket](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/realtime-audio-websockets) | [AudioHook Protocol](https://developer.genesys.cloud/devapps/audiohook)

The Audio Bridge is a WebSocket server that:
1. Accepts Genesys AudioHook connections (incoming caller audio)
2. Opens a WebSocket to Foundry's Realtime API
3. Forwards audio bidirectionally

**`audio_bridge.py`:**
```python
import asyncio
import base64
import json
import os
import aiohttp
from fastapi import FastAPI, WebSocket
from azure.identity import DefaultAzureCredential, get_bearer_token_provider

app = FastAPI()

ENDPOINT = os.environ["AZURE_OPENAI_ENDPOINT"]
DEPLOYMENT = os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-realtime")

SYSTEM_PROMPT = """You are an IT Service Desk Level 1 Support Agent handling voice calls.
Keep responses concise and conversational — you are speaking, not writing.
Ask one question at a time. Create a ticket for every issue.
Escalate to Level 2 if you cannot resolve within your scope."""


def get_realtime_ws_url():
    host = ENDPOINT.replace("https://", "").rstrip("/")
    return f"wss://{host}/openai/v1/realtime?model={DEPLOYMENT}"


def get_token():
    credential = DefaultAzureCredential()
    provider = get_bearer_token_provider(credential, "https://ai.azure.com/.default")
    return provider()


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.websocket("/audiohook")
async def audiohook(ws: WebSocket):
    """Genesys AudioHook WebSocket endpoint."""
    await ws.accept()
    token = get_token()

    async with aiohttp.ClientSession() as session:
        headers = {"Authorization": f"Bearer {token}"}
        async with session.ws_connect(get_realtime_ws_url(), headers=headers) as foundry:
            # Configure the Realtime session
            await foundry.send_json({
                "type": "session.update",
                "session": {
                    "type": "realtime",
                    "instructions": SYSTEM_PROMPT,
                    "output_modalities": ["audio"],
                    "audio": {
                        "input": {
                            "format": {"type": "audio/pcm", "rate": 24000},
                            "transcription": {"model": "whisper-1"},
                            "turn_detection": {
                                "type": "server_vad",
                                "threshold": 0.5,
                                "prefix_padding_ms": 300,
                                "silence_duration_ms": 600,
                            },
                        },
                        "output": {
                            "voice": "alloy",
                            "format": {"type": "audio/pcm", "rate": 24000},
                        },
                    },
                },
            })

            # Stream audio bidirectionally
            await asyncio.gather(
                _genesys_to_foundry(ws, foundry),
                _foundry_to_genesys(ws, foundry),
            )


async def _genesys_to_foundry(genesys_ws, foundry_ws):
    """Forward caller audio from Genesys to Foundry Realtime API."""
    try:
        while True:
            data = await genesys_ws.receive()
            if "text" in data:
                msg = json.loads(data["text"])
                if msg.get("type") == "close":
                    break
                elif msg.get("type") == "ping":
                    await genesys_ws.send_json({"type": "pong"})
            elif "bytes" in data:
                audio_b64 = base64.b64encode(data["bytes"]).decode()
                await foundry_ws.send_json({
                    "type": "input_audio_buffer.append",
                    "audio": audio_b64,
                })
    except Exception:
        pass


async def _foundry_to_genesys(genesys_ws, foundry_ws):
    """Forward Foundry audio responses back to Genesys."""
    try:
        async for msg in foundry_ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                event = json.loads(msg.data)
                if event.get("type") == "response.audio.delta":
                    audio_bytes = base64.b64decode(event["delta"])
                    await genesys_ws.send_bytes(audio_bytes)
    except Exception:
        pass
```

**`requirements.txt`:**
```
fastapi>=0.115.0
uvicorn>=0.30.0
aiohttp>=3.9.0
azure-identity>=1.17.0
```

**Run locally:**
```bash
AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com \
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-realtime \
uvicorn audio_bridge:app --host 0.0.0.0 --port 8000
```

---

## Step 3: Deploy the Audio Bridge to Azure

```bash
# Create App Service with WebSocket support
az webapp create \
  --resource-group <rg> \
  --plan <app-service-plan> \
  --name genesys-foundry-audio \
  --runtime "PYTHON:3.11"

# Enable WebSockets (required for AudioHook)
az webapp config set \
  --resource-group <rg> \
  --name genesys-foundry-audio \
  --web-sockets-enabled true

# Assign Managed Identity (no API keys needed)
az webapp identity assign \
  --name genesys-foundry-audio \
  --resource-group <rg>

# Grant access to Foundry Realtime API
az role assignment create \
  --assignee <managed-identity-principal-id> \
  --role "Cognitive Services OpenAI User" \
  --scope /subscriptions/<sub>/resourceGroups/<rg>

# Set environment variables
az webapp config appsettings set \
  --resource-group <rg> \
  --name genesys-foundry-audio \
  --settings \
    AZURE_OPENAI_ENDPOINT="https://<your-resource>.openai.azure.com" \
    AZURE_OPENAI_DEPLOYMENT_NAME="gpt-realtime"

# Deploy your code
az webapp up --name genesys-foundry-audio --resource-group <rg>
```

Your endpoint: `wss://genesys-foundry-audio.azurewebsites.net/audiohook`

---

## Step 4: Configure Genesys AudioHook

> **Docs**: [AudioHook Protocol](https://developer.genesys.cloud/devapps/audiohook) | [Security](https://developer.genesys.cloud/devapps/audiohook/security)

1. Log in to **Genesys Cloud Admin**
2. Go to **Integrations** → **+ Add Integration**
3. Search **"AudioHook"** → Install
4. Configure:

| Setting | Value |
|---------|-------|
| **Name** | `Foundry-Voice-Agent` |
| **Connection URI** | `wss://genesys-foundry-audio.azurewebsites.net/audiohook` |
| **Channel** | Mono (1 channel) |
| **Sample Rate** | 24000 Hz |
| **Bit Depth** | 16-bit (PCM16) |

5. Under **Credentials** tab: add shared secret or API key
6. Click **Activate**

---

## Step 5: Create Genesys Architect Call Flow

> **Docs**: [About Architect](https://help.genesys.cloud/articles/about-architect/)

1. Go to **Admin** → **Architect** → **Inbound Call Flows**
2. Create new flow: `IT-Support-Voice-Agent`
3. Design the flow:

```mermaid
graph TD
    A["📞 Call Arrives"] --> B["Play Welcome:<br/>'Welcome to IT Support'"]
    B --> C["Enable AudioHook:<br/>Foundry-Voice-Agent"]
    C --> D{"AudioHook<br/>Session Active"}
    D -->|"Agent handles<br/>conversation"| D
    D -->|"Transfer signal"| E["Transfer to<br/>Live Agent Queue"]
    D -->|"Disconnect signal"| F["Play: 'Thank you,<br/>goodbye'"]
    D -->|"Error / Timeout"| G["Transfer to<br/>Fallback Queue"]
    F --> H["End Call"]
    E --> H
    G --> H

    style A fill:#4a90d9,color:#fff
    style C fill:#5c2d91,color:#fff
    style E fill:#ff6b35,color:#fff
    style G fill:#d13438,color:#fff
    style H fill:#666,color:#fff
```

4. **Publish** the flow
5. Go to **Telephony** → **Phone Numbers** → assign your DID to this flow

---

## Step 6: Test

1. **Health check**: `curl https://genesys-foundry-audio.azurewebsites.net/health`
2. **Call the number** assigned to your flow
3. Speak an IT issue (e.g., "My password is locked")
4. Verify the agent responds via voice
5. Test escalation: say "Transfer me to a human"
6. Check **Genesys Interaction Viewer** for the call log
7. Check **Foundry Traces** tab for agent reasoning

---

## Security

> **Genesys**: [AudioHook Security](https://developer.genesys.cloud/devapps/audiohook/security) | **Microsoft**: [Authenticate to Azure AI](https://learn.microsoft.com/en-us/azure/ai-services/authentication)

| Layer | Method |
|-------|--------|
| Genesys → Audio Bridge | Shared secret in AudioHook config + IP allowlist |
| Audio Bridge → Foundry | **Managed Identity** (scope: `https://ai.azure.com/.default`) |
| Network | WSS (TLS 1.2+) only |
| RBAC role | `Cognitive Services OpenAI User` |

**IP allowlist** (restrict App Service to Genesys IPs only):
```bash
az webapp config access-restriction add \
  --resource-group <rg> \
  --name genesys-foundry-audio \
  --rule-name "Genesys-Cloud" \
  --ip-address <genesys-ip-range> \
  --priority 100
```
> Genesys IPs: https://help.genesys.cloud/articles/public-ip-addresses/

---

## Monitoring

| What | Where |
|------|-------|
| Audio Bridge health & latency | Application Insights on App Service |
| Agent reasoning & tool calls | Foundry portal → Traces tab |
| Call recordings & transcripts | Genesys Interaction Viewer |
| WebSocket connection status | AudioHook logs in Genesys Admin |

### Key Metrics
| Metric | Target |
|--------|--------|
| First-byte audio latency | < 500ms |
| Containment rate | > 60% (calls resolved without transfer) |
| Error rate | < 1% |
| WebSocket uptime | > 99.9% |

---

## Costs

| Component | Pricing |
|-----------|---------|
| Foundry Realtime API | Per audio-minute — [Azure OpenAI pricing](https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/) |
| Azure App Service | App Service plan (Basic+ for WebSocket support) |
| Genesys AudioHook | Add-on license — contact Genesys sales |
| Phone number (DID) | Genesys telephony charges |

---

## Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| No audio response | WebSocket not connecting to Foundry | Verify `AZURE_OPENAI_ENDPOINT` env var; check Managed Identity has RBAC role |
| 401 from Foundry | Token expired or wrong scope | Use scope `https://ai.azure.com/.default`; verify `Cognitive Services OpenAI User` role |
| AudioHook disconnects | Missing keepalive | Implement ping/pong per [AudioHook protocol](https://developer.genesys.cloud/devapps/audiohook/session-walkthrough#pings-and-keepalive) |
| Echo in audio | Input audio fed back as output | Ensure bridge only forwards `response.audio.delta` events, not input |
| High latency (>2s) | App Service cold start | Use B1+ plan (always warm); avoid Consumption plan |
| Session timeout | Realtime sessions max 60 min | Implement session renewal before timeout |
| Rate limit (429) | Quota exceeded | Check [Azure OpenAI quotas](https://learn.microsoft.com/en-us/azure/ai-services/openai/quotas-limits); implement backoff |
| Caller can't interrupt | VAD not configured | Set `turn_detection.type` to `server_vad` in session config |

---

## Production Checklist

- [ ] App Service deployed with WebSocket enabled
- [ ] Managed Identity assigned with `Cognitive Services OpenAI User` role
- [ ] Application Insights enabled
- [ ] IP allowlist configured (Genesys IPs only)
- [ ] Health endpoint (`/health`) returning 200
- [ ] Ping/pong keepalive implemented for AudioHook
- [ ] Graceful fallback to live agent on any error
- [ ] Audio format validated: PCM16, 24kHz, mono
- [ ] Load tested at expected concurrent call volume
- [ ] Session cleanup on disconnect
- [ ] GDPR: data retention policies configured
