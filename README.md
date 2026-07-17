# Genesys ↔ Azure AI Foundry Agent Integration Demo

This demo simulates how **Genesys Cloud CX** connects to an **Azure AI Foundry Agent** via a middleware API — without requiring a real Genesys environment.

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────────┐
│  Genesys Cloud   │────▶│  Middleware API   │────▶│  Azure AI Foundry   │
│  (Simulated)     │◀────│  (Bridge)         │◀────│  Agent              │
│                  │     │                    │     │                     │
│  Bot Connector   │     │  - Message routing │     │  - Process queries  │
│  Web Messaging   │     │  - Session mgmt    │     │  - Return responses │
│  Agent Desktop   │     │  - Format convert  │     │  - Tool calling     │
└─────────────────┘     └──────────────────┘     └─────────────────────┘
```

## Components

| Component | File | Description |
|-----------|------|-------------|
| Genesys Simulator | `genesys_simulator.py` | Mimics Genesys Bot Connector API behavior |
| Middleware Bridge | `middleware.py` | Translates between Genesys and Foundry Agent formats |
| Demo Chat UI | `demo_ui.py` | Browser-based chat UI showing both Genesys and agent sides |
| Config | `config.py` | Connection settings (Foundry endpoint, agent ID, etc.) |

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure
Copy `.env.example` to `.env` and fill in your Foundry agent details:
```bash
cp .env.example .env
```

### 3. Run the demo
```bash
python run_demo.py
```
Open http://localhost:8000 in your browser.

### 4. Run without Foundry (mock mode)
If you don't have a Foundry agent yet, run in mock mode:
```bash
python run_demo.py --mock
```

## What the Customer Sees

1. **Chat UI** simulating a Genesys web messaging widget
2. **Live message flow** showing: Customer → Genesys → Middleware → Foundry Agent → back
3. **Message trace panel** showing the API payloads at each hop
4. **Agent handoff** demo: bot escalates to a live agent when it can't help

## Production Deployment

In production, replace the Genesys Simulator with:
1. A real **Genesys Bot Connector** integration (Admin → Integrations → Add)
2. Point the Bot Connector webhook URL to the deployed Middleware API
3. Deploy the Middleware as an **Azure Function** or **App Service**
