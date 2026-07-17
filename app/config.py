"""Central configuration loaded from environment / .env."""
from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()


def _clean(url: str | None) -> str:
    return (url or "").rstrip("/")


# Azure OpenAI / realtime
AZURE_OPENAI_ENDPOINT = _clean(os.getenv("AZURE_OPENAI_ENDPOINT"))
AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2025-04-01-preview")
REALTIME_DEPLOYMENT = os.getenv("REALTIME_DEPLOYMENT", "gpt-realtime")
EMBEDDING_DEPLOYMENT = os.getenv("EMBEDDING_DEPLOYMENT", "text-embedding-3-small")

# Foundry project + Bing grounding
FOUNDRY_PROJECT_ENDPOINT = _clean(os.getenv("FOUNDRY_PROJECT_ENDPOINT"))
BING_CONNECTION_NAME = os.getenv("BING_CONNECTION_NAME", "bing-grounding")
BING_AGENT_MODEL = os.getenv("BING_AGENT_MODEL", "gpt-4o-mini")

# Genesys Cloud
GENESYS_BASE_URL = _clean(os.getenv("GENESYS_BASE_URL", "http://127.0.0.1:8081"))
GENESYS_CLIENT_ID = os.getenv("GENESYS_CLIENT_ID", "mock-client-id")
GENESYS_CLIENT_SECRET = os.getenv("GENESYS_CLIENT_SECRET", "mock-client-secret")
GENESYS_QUEUE_ID = os.getenv("GENESYS_QUEUE_ID", "support-queue-1")

# App
APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8080"))


def realtime_ws_url() -> str:
    """WebSocket URL for the Azure OpenAI realtime API."""
    host = AZURE_OPENAI_ENDPOINT.replace("https://", "").replace("http://", "")
    return (
        f"wss://{host}/openai/realtime"
        f"?api-version={AZURE_OPENAI_API_VERSION}"
        f"&deployment={REALTIME_DEPLOYMENT}"
    )


# ---- Microsoft Entra ID auth (key auth is disabled on the resource) ----
COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
_credential = None


def get_credential():
    """Shared DefaultAzureCredential (uses `az login`, managed identity, etc.)."""
    global _credential
    if _credential is None:
        from azure.identity import DefaultAzureCredential

        _credential = DefaultAzureCredential()
    return _credential


def get_token_provider():
    from azure.identity import get_bearer_token_provider

    return get_bearer_token_provider(get_credential(), COGNITIVE_SCOPE)


def get_bearer_token() -> str:
    return get_credential().get_token(COGNITIVE_SCOPE).token
