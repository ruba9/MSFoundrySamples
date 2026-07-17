"""Bridge between a browser WebSocket and the Azure OpenAI realtime API.

Handles bidirectional audio + text streaming and executes tool calls
(knowledge base, Bing web search, Genesys escalation).
"""
from __future__ import annotations

import asyncio
import json
import logging

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from . import config
from .tools import TOOL_DEFS, dispatch

log = logging.getLogger("bridge")
logging.basicConfig(level=logging.INFO)

SYSTEM_PROMPT = """You are "Genysis", a professional bilingual (English and Arabic) \
IT & customer-support ticketing voice agent.

Behaviour:
- Detect whether the caller speaks English or Arabic and ALWAYS reply in that same language.
- Greet briefly, then ask what problem they are facing.
- For any support question, FIRST call search_knowledge_base to find official steps.
- Reason step by step about the caller's issue, then explain the solution clearly and \
concisely, one step at a time, checking if it worked.
- If the knowledge base does not cover it, call web_search for current public information.
- If the issue cannot be solved with self-service, or the caller asks for a human, call \
create_support_case to open a Genesys Cloud case and give the caller the case reference.
- Be warm, patient and concise. Never invent knowledge-base article IDs or case numbers.
"""

SESSION_CONFIG = {
    "type": "session.update",
    "session": {
        "modalities": ["audio", "text"],
        "instructions": SYSTEM_PROMPT,
        "voice": "alloy",
        "input_audio_format": "pcm16",
        "output_audio_format": "pcm16",
        "input_audio_transcription": {"model": "whisper-1"},
        "turn_detection": {
            "type": "server_vad",
            "threshold": 0.5,
            "prefix_padding_ms": 300,
            "silence_duration_ms": 600,
            "create_response": True,
        },
        "tools": TOOL_DEFS,
        "tool_choice": "auto",
        "temperature": 0.7,
    },
}


async def _handle_tool_call(azure_ws, call_id: str, name: str, arguments: str, client_ws) -> None:
    try:
        args = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError:
        args = {}
    await client_ws.send_json({"type": "tool.start", "name": name, "args": args})
    result = await dispatch(name, args)
    await client_ws.send_json({"type": "tool.result", "name": name, "result": result})
    # Return the tool output to the model and ask it to continue speaking.
    await azure_ws.send(
        json.dumps(
            {
                "type": "conversation.item.create",
                "item": {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": result,
                },
            }
        )
    )
    await azure_ws.send(json.dumps({"type": "response.create"}))


async def _client_to_azure(client_ws: WebSocket, azure_ws) -> None:
    audio_chunks = 0
    while True:
        raw = await client_ws.receive_text()
        msg = json.loads(raw)
        mtype = msg.get("type")

        if mtype == "audio":
            audio_chunks += 1
            if audio_chunks == 1 or audio_chunks % 50 == 0:
                log.info("client audio chunks received: %d", audio_chunks)
            await azure_ws.send(
                json.dumps(
                    {"type": "input_audio_buffer.append", "audio": msg["audio"]}
                )
            )
        elif mtype == "text":
            await azure_ws.send(
                json.dumps(
                    {
                        "type": "conversation.item.create",
                        "item": {
                            "type": "message",
                            "role": "user",
                            "content": [{"type": "input_text", "text": msg["text"]}],
                        },
                    }
                )
            )
            await azure_ws.send(json.dumps({"type": "response.create"}))
        elif mtype == "interrupt":
            await azure_ws.send(json.dumps({"type": "response.cancel"}))


async def _azure_to_client(azure_ws, client_ws: WebSocket) -> None:
    async for raw in azure_ws:
        event = json.loads(raw)
        etype = event.get("type")

        if etype == "response.audio.delta":
            await client_ws.send_json({"type": "audio", "audio": event["delta"]})

        elif etype == "response.audio_transcript.delta":
            await client_ws.send_json(
                {"type": "assistant.delta", "text": event.get("delta", "")}
            )

        elif etype == "response.audio_transcript.done":
            await client_ws.send_json(
                {"type": "assistant.done", "text": event.get("transcript", "")}
            )

        elif etype == "conversation.item.input_audio_transcription.completed":
            await client_ws.send_json(
                {"type": "user.transcript", "text": event.get("transcript", "")}
            )

        elif etype == "input_audio_buffer.speech_started":
            log.info("VAD: speech_started")
            await client_ws.send_json({"type": "speech.started"})

        elif etype == "input_audio_buffer.speech_stopped":
            log.info("VAD: speech_stopped")

        elif etype == "conversation.item.input_audio_transcription.failed":
            log.warning("transcription failed: %s", event.get("error"))

        elif etype == "response.created":
            log.info("response.created")

        elif etype == "response.done":
            status = event.get("response", {}).get("status")
            log.info("response.done status=%s", status)

        elif etype == "response.function_call_arguments.done":
            await _handle_tool_call(
                azure_ws,
                event["call_id"],
                event["name"],
                event.get("arguments", "{}"),
                client_ws,
            )

        elif etype == "error":
            log.warning("azure error: %s", event.get("error", {}))
            await client_ws.send_json(
                {"type": "error", "error": event.get("error", {})}
            )


async def run_bridge(client_ws: WebSocket) -> None:
    await client_ws.accept()
    url = config.realtime_ws_url()
    headers = {"Authorization": f"Bearer {config.get_bearer_token()}"}
    try:
        async with websockets.connect(
            url, additional_headers=headers, max_size=None
        ) as azure_ws:
            await azure_ws.send(json.dumps(SESSION_CONFIG))
            await client_ws.send_json({"type": "ready"})
            up = asyncio.create_task(_client_to_azure(client_ws, azure_ws))
            down = asyncio.create_task(_azure_to_client(azure_ws, client_ws))
            done, pending = await asyncio.wait(
                {up, down}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        try:
            await client_ws.send_json({"type": "error", "error": {"message": str(exc)}})
        except Exception:
            pass
