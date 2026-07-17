import os
from dotenv import load_dotenv

load_dotenv()


# Azure AI Foundry settings
FOUNDRY_ENDPOINT = os.getenv("FOUNDRY_ENDPOINT", "")
FOUNDRY_AGENT_ID = os.getenv("FOUNDRY_AGENT_ID", "")

# Demo server settings
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))

# Mock mode (no real Foundry agent needed)
MOCK_MODE = os.getenv("MOCK_MODE", "false").lower() == "true"
