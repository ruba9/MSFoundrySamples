"""End-to-end test of the Genysis voice ticketing solution.

Spins up the Genesys mock in-process, then verifies:
  1. Multilingual KB vector search (English + Arabic).
  2. Genesys escalation path (create_support_case -> mock records the case).
  3. A live realtime conversation where gpt-realtime reasons over a ticket,
     calls the knowledge-base tool, and escalates to Genesys via tool calling.

Run:  python scripts/e2e_test.py
(Requires `az login` only if you also want to exercise Bing web search.)
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.genesys import genesys  # noqa: E402
from app.kb import kb  # noqa: E402
from app.tools import TOOL_DEFS, dispatch  # noqa: E402
from app.realtime_bridge import SYSTEM_PROMPT  # noqa: E402

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{PASS if ok else FAIL}] {name}" + (f" — {detail}" if detail else ""))


# --------------------------------------------------------------------------
def start_mock() -> None:
    port = int(config.GENESYS_BASE_URL.rsplit(":", 1)[-1])
    server = uvicorn.Server(
        uvicorn.Config("mock.genesys_mock:app", host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        try:
            httpx.get(f"{config.GENESYS_BASE_URL}/api/v2/mock/cases", timeout=1)
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("Genesys mock did not start")


# --------------------------------------------------------------------------
def test_kb() -> None:
    kb.load()
    en = kb.search("I forgot my password and I'm locked out", lang="en")
    check("KB English search", bool(en) and en[0]["id"] == "KB-001", en[0]["id"] if en else "no result")

    ar = kb.search("نسيت كلمة المرور ولا أستطيع الدخول", lang="ar")
    check("KB Arabic search", bool(ar) and ar[0]["id"] == "KB-101", ar[0]["id"] if ar else "no result")


async def test_genesys() -> None:
    before = httpx.get(f"{config.GENESYS_BASE_URL}/api/v2/mock/cases").json()["total"]
    case = await genesys.create_support_case(
        summary="VPN down, error 809", customer_name="Test User", priority="high", language="en"
    )
    after = httpx.get(f"{config.GENESYS_BASE_URL}/api/v2/mock/cases").json()["total"]
    check(
        "Genesys escalation creates a case",
        bool(case.get("case_id")) and after == before + 1,
        f"case_id={case.get('case_id')}",
    )


# --------------------------------------------------------------------------
async def realtime_turn(user_text: str) -> tuple[str, list[str]]:
    """Drive one text turn through gpt-realtime, executing tool calls."""
    url = config.realtime_ws_url()
    session = {
        "type": "session.update",
        "session": {
            "modalities": ["text"],
            "instructions": SYSTEM_PROMPT,
            "tools": TOOL_DEFS,
            "tool_choice": "auto",
            "turn_detection": None,
            "temperature": 0.6,
        },
    }
    tools_called: list[str] = []
    final_text = ""
    headers = {"Authorization": f"Bearer {config.get_bearer_token()}"}
    async with websockets.connect(url, additional_headers=headers, max_size=None) as ws:
        await ws.send(json.dumps(session))
        await ws.send(json.dumps({
            "type": "conversation.item.create",
            "item": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": user_text}]},
        }))
        await ws.send(json.dumps({"type": "response.create", "response": {"modalities": ["text"]}}))

        async for raw in ws:
            ev = json.loads(raw)
            t = ev.get("type")
            if t == "response.function_call_arguments.done":
                name, call_id = ev["name"], ev["call_id"]
                tools_called.append(name)
                out = await dispatch(name, json.loads(ev.get("arguments") or "{}"))
                await ws.send(json.dumps({
                    "type": "conversation.item.create",
                    "item": {"type": "function_call_output", "call_id": call_id, "output": out},
                }))
                await ws.send(json.dumps({"type": "response.create", "response": {"modalities": ["text"]}}))
            elif t == "response.text.delta":
                final_text += ev.get("delta", "")
            elif t == "response.output_text.delta":
                final_text += ev.get("delta", "")
            elif t == "response.done":
                # Done only counts as final when no tool call is pending in this response
                status = ev.get("response", {}).get("status")
                outputs = ev.get("response", {}).get("output", [])
                has_fc = any(o.get("type") == "function_call" for o in outputs)
                if not has_fc and status == "completed":
                    break
            elif t == "error":
                raise RuntimeError(ev.get("error"))
    return final_text.strip(), tools_called


async def test_realtime_e2e() -> None:
    # Scenario 1: self-service — the model should consult the knowledge base.
    text1, tools1 = await realtime_turn(
        "Reply in English. My VPN keeps disconnecting with error 809. How do I fix it?"
    )
    check("Realtime self-service response", bool(text1), text1[:70] + ("…" if len(text1) > 70 else ""))
    check("Model used knowledge base", "search_knowledge_base" in tools1, f"tools={tools1}")

    # Scenario 2: escalation — the model should open a Genesys case that the mock records.
    before = httpx.get(f"{config.GENESYS_BASE_URL}/api/v2/mock/cases").json()["total"]
    text2, tools2 = await realtime_turn(
        "Reply in English. My name is Sara. I already followed every password reset and "
        "unlock step multiple times and I am still completely locked out. Self-service "
        "has not worked. This is urgent — please escalate now and open a support case."
    )
    after = httpx.get(f"{config.GENESYS_BASE_URL}/api/v2/mock/cases").json()["total"]
    check("Realtime escalation response", bool(text2), text2[:70] + ("…" if len(text2) > 70 else ""))
    check("Model escalated to Genesys", "create_support_case" in tools2, f"tools={tools2}")
    check("Genesys mock recorded model's case", after == before + 1, f"{before}->{after}")


# --------------------------------------------------------------------------
async def main() -> None:
    print("=== Genysis end-to-end test ===\n")
    start_mock()
    test_kb()
    await test_genesys()
    try:
        await test_realtime_e2e()
    except Exception as exc:  # noqa: BLE001
        check("Realtime end-to-end", False, str(exc))

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
