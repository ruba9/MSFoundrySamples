"""
Genesys Mimic — Foundry Voice Agent Demo

Usage:
    python run_demo.py          # Live mode (streams audio to Foundry Realtime API)
    python run_demo.py --mock   # Mock mode (no Foundry needed, uses browser TTS)
"""

import sys
import os

if "--mock" in sys.argv:
    os.environ["MOCK_MODE"] = "true"

import uvicorn
import config

if __name__ == "__main__":
    mode = "MOCK" if config.MOCK_MODE else "LIVE (Foundry Realtime API)"
    print(f"\n{'='*60}")
    print(f"  Genesys Mimic — IT Service Desk Voice Agent")
    print(f"  Mode: {mode}")
    print(f"  URL:  http://{config.HOST}:{config.PORT}")
    if not config.MOCK_MODE:
        print(f"  Foundry Endpoint: {config.FOUNDRY_ENDPOINT or '(not set)'}")
    print(f"{'='*60}\n")

    if not config.MOCK_MODE and not config.FOUNDRY_ENDPOINT:
        print("⚠  FOUNDRY_ENDPOINT not set. Run with --mock or configure .env")
        print("   Example: python run_demo.py --mock\n")
        sys.exit(1)

    uvicorn.run("demo_ui:app", host=config.HOST, port=config.PORT, reload=True)
