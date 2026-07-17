# Prerequisites — Genysis Voice Ticketing Agent (Mock Genesys Setup)

This document lists **everything you need** to run the Genysis voice agent with the **mock Genesys** backend — accounts, access/permissions, Azure resources, tooling, and configuration. With this setup you need **no real Genesys org**; only the Azure AI half is real.

> For the escalation architecture and step-by-step usage, see [INTEGRATION_GUIDE_MOCK.md](INTEGRATION_GUIDE_MOCK.md).

---

## 1. At a glance

| Category | Requirement | Needed for |
|---|---|---|
| Local tooling | Python 3.10+, Git, Azure CLI | Running the app + auth |
| Azure account | Subscription + signed-in identity (`az login`) | Entra ID auth to Foundry |
| Azure AI Foundry | Project + `gpt-realtime` + `text-embedding-3-small` | Voice + KB search |
| Bing grounding *(optional)* | Grounding-with-Bing resource + project connection | `web_search` tool |
| RBAC roles | Cognitive Services OpenAI User **+** Cognitive Services User | Calling the models |
| Genesys | **None** — the mock replaces it | Escalation testing |

---

## 2. Local tooling

| Tool | Version | Install / Check |
|---|---|---|
| Python | 3.10+ | https://www.python.org/downloads/ — `python --version` |
| Git | any recent | https://git-scm.com/ — `git --version` |
| Azure CLI | 2.60+ | https://learn.microsoft.com/cli/azure/install-azure-cli — `az version` |

Install Python dependencies (from the project root):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Key packages (see [requirements.txt](requirements.txt)): `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`, `numpy`, `openai`, `azure-identity`, `azure-ai-projects`, `azure-ai-agents`, `python-dotenv`, `pydantic`.

---

## 3. Azure account & authentication

The Foundry resource has **API-key auth disabled**, so the app authenticates with **Microsoft Entra ID** via `DefaultAzureCredential`. You must be signed in:

```powershell
az login
az account set --subscription "<your-subscription-id>"
```

`DefaultAzureCredential` resolves your identity from (in order) environment vars → managed identity → **Azure CLI** (`az login`). In production, a **managed identity** on the host (App Service / Container Apps) works the same way — no keys anywhere.

---

## 4. Azure resources to deploy

### 4.1 Azure AI Foundry project
- An Azure AI Foundry (Cognitive Services) account + project.
- Create via [Azure AI Foundry portal](https://ai.azure.com) → **Create project**, or see [Create Foundry resources](https://learn.microsoft.com/en-us/azure/foundry/tutorials/quickstart-create-foundry-resources).
- Note the **endpoint** (`https://<resource>.openai.azure.com/`) and the **project endpoint** (`https://<resource>.services.ai.azure.com/api/projects/<project>`).

### 4.2 Model deployments (required)
In the Foundry portal → your project → **Models + endpoints** → **Deploy model**:

| Deployment | Purpose | Env var |
|---|---|---|
| `gpt-realtime` | Voice STT + reasoning + TTS | `REALTIME_DEPLOYMENT` |
| `text-embedding-3-small` | Multilingual KB vector search (EN/AR) | `EMBEDDING_DEPLOYMENT` |

> Ensure your subscription has **quota** for `gpt-realtime` in your region (e.g. Sweden Central) before deploying.

### 4.3 Grounding with Bing (optional — for the `web_search` tool)
Only needed if you want the agent to search the public web. Without it, the app degrades gracefully to KB-only answers.

- One-time infra is provided in [infra/bing_grounding.bicep](infra/bing_grounding.bicep): it creates a **Grounding with Bing** resource (`Microsoft.Bing/accounts`, SKU `G1`) and a **project connection** named `bing-grounding`.
- Deploy at resource-group scope:

```powershell
az deployment group create `
  --resource-group <your-rg> `
  --template-file infra/bing_grounding.bicep `
  --parameters foundryAccountName=<foundry-account> projectName=<project-name>
```

| Deployment | Purpose | Env var |
|---|---|---|
| `gpt-4o-mini` (chat model) | Backs the Bing grounding helper agent | `BING_AGENT_MODEL` |
| Bing connection | Grounding-with-Bing project connection | `BING_CONNECTION_NAME` |

---

## 5. Required access / RBAC roles

Grant your signed-in identity (or the production managed identity) these roles **on the Foundry account** (scope: the Cognitive Services account or its resource group):

| Role | Why |
|---|---|
| **Cognitive Services OpenAI User** | Call `gpt-realtime` + embeddings |
| **Cognitive Services User** | Foundry project / agents (Bing grounding) |

Assign with the CLI:

```powershell
$me = az ad signed-in-user show --query id -o tsv
$scope = "/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.CognitiveServices/accounts/<foundry-account>"

az role assignment create --assignee $me --role "Cognitive Services OpenAI User" --scope $scope
az role assignment create --assignee $me --role "Cognitive Services User" --scope $scope
```

> To **assign roles** you need `Microsoft.Authorization/roleAssignments/write` (e.g. **Owner** or **User Access Administrator**) on the scope. If you lack it, ask a subscription admin to grant the two roles above to your identity.

---

## 6. Genesys — mock (no real resource)

Nothing to deploy. The mock ([mock/genesys_mock.py](mock/genesys_mock.py)) mimics the Genesys Platform API locally and accepts **placeholder** credentials:

| Env var | Mock value | Notes |
|---|---|---|
| `GENESYS_BASE_URL` | `http://127.0.0.1:8081` | Points at the local mock |
| `GENESYS_CLIENT_ID` | `mock-client-id` | Any non-empty string works |
| `GENESYS_CLIENT_SECRET` | `mock-client-secret` | Any non-empty string works |
| `GENESYS_QUEUE_ID` | `support-queue-1` | Stub routing queue |

Run the mock in its own terminal:

```powershell
uvicorn mock.genesys_mock:app --host 127.0.0.1 --port 8081
```

> To go live later, swap only these four vars for a real org — no code changes. See [INTEGRATION_GUIDE_MOCK.md](INTEGRATION_GUIDE_MOCK.md#going-live-with-real-genesys-cloud).

---

## 7. Configuration (`.env`)

Copy the template and fill in your Azure values (Genesys stays on the mock defaults):

```powershell
Copy-Item .env.example .env
```

Required keys (see [.env.example](.env.example)):

```
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_VERSION=2025-04-01-preview
REALTIME_DEPLOYMENT=gpt-realtime
EMBEDDING_DEPLOYMENT=text-embedding-3-small
FOUNDRY_PROJECT_ENDPOINT=https://<resource>.services.ai.azure.com/api/projects/<project>
BING_CONNECTION_NAME=bing-grounding
BING_AGENT_MODEL=gpt-4o-mini
GENESYS_BASE_URL=http://127.0.0.1:8081
GENESYS_CLIENT_ID=mock-client-id
GENESYS_CLIENT_SECRET=mock-client-secret
GENESYS_QUEUE_ID=support-queue-1
```

> `.env` is **gitignored** — never commit real secrets. The mock needs no real credentials.

---

## 8. Network / runtime requirements

- **Outbound HTTPS (443)** to `*.openai.azure.com`, `*.services.ai.azure.com`, and `login.microsoftonline.com` (Entra ID).
- **Localhost ports**: `8080` (voice agent) and `8081` (Genesys mock) must be free.
- **Microphone + modern browser** (Chrome/Edge) for the voice UI at `http://127.0.0.1:8080`.
- Audio is PCM16 mono @ 24 kHz in both directions.

---

## 9. Verify your setup

```powershell
# 1. Signed in?
az account show --query "{sub:name, user:user.name}" -o table

# 2. Dependencies import?
.\.venv\Scripts\python.exe -c "import fastapi, uvicorn, openai, azure.identity, numpy; print('deps OK')"

# 3. Start the two services (separate terminals)
uvicorn mock.genesys_mock:app --host 127.0.0.1 --port 8081
uvicorn app.main:app --host 127.0.0.1 --port 8080

# 4. Health checks
Invoke-RestMethod http://127.0.0.1:8080/healthz             # status: ok, kb_articles > 0
Invoke-RestMethod http://127.0.0.1:8080/api/genesys/health  # genesys_reachable: true

# 5. Full end-to-end validation (KB + escalation + live gpt-realtime)
.\.venv\Scripts\python.exe scripts\e2e_test.py              # expect 8/8 checks passed
```

---

## 10. Prerequisites checklist

- [ ] Python 3.10+, Git, Azure CLI installed
- [ ] Virtual env created and `requirements.txt` installed
- [ ] `az login` completed; correct subscription selected
- [ ] Foundry project created; endpoints noted
- [ ] `gpt-realtime` deployed (with quota in your region)
- [ ] `text-embedding-3-small` deployed
- [ ] **Cognitive Services OpenAI User** + **Cognitive Services User** granted to your identity
- [ ] *(optional)* Bing grounding resource + connection deployed; `gpt-4o-mini` deployed
- [ ] `.env` created from `.env.example` with Azure values filled in
- [ ] Genesys mock running on port 8081 (placeholder creds)
- [ ] Health checks pass; `scripts/e2e_test.py` reports 8/8
