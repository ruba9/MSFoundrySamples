"""
Real-Time Voice Bridge: Browser ↔ Azure AI Foundry Agent (Voice Mode)

Streams audio bidirectionally between the browser microphone/speaker
and the Foundry Agent's real-time voice API via WebSocket.

Flow:
  Browser Mic → WebSocket → This Server → Foundry Realtime API → Audio back → Browser Speaker

This is what Genesys AudioHook would do in production:
  Phone Caller → Genesys AudioHook → WebSocket → This Server → Foundry Realtime API → Audio → Genesys → Caller
"""

import asyncio
import base64
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect
from azure.identity import DefaultAzureCredential

import config

logger = logging.getLogger(__name__)


def _get_token() -> str:
    """Get an access token for the Foundry API."""
    import os
    # Use pre-fetched token if available (avoids az CLI PATH issues)
    env_token = os.getenv("AZURE_OPENAI_TOKEN", "")
    if env_token:
        logger.info("Using token from AZURE_OPENAI_TOKEN env var")
        return env_token

    credential = DefaultAzureCredential()
    token = credential.get_token("https://cognitiveservices.azure.com/.default")
    return token.token


def get_realtime_ws_url() -> str:
    """
    Construct the Foundry agent real-time WebSocket URL.
    Format: wss://<host>/openai/v1/realtime?model=<deployment>
    """
    endpoint = config.FOUNDRY_ENDPOINT
    if endpoint.startswith("https://"):
        host = endpoint.replace("https://", "")
    else:
        host = endpoint

    # Extract base host (before /api/projects/...)
    base_host = host.split("/")[0]

    # Try gpt-realtime-2 first, fallback to gpt-realtime
    return f"wss://{base_host}/openai/v1/realtime?model=gpt-realtime-2"


async def handle_realtime_voice(websocket: WebSocket):
    """
    WebSocket handler that bridges browser audio to Foundry's real-time voice API.

    Protocol (browser ↔ this server):
      Browser sends:  { "type": "audio", "data": "<base64 PCM16 audio>" }
      Browser sends:  { "type": "commit" }  (end of speech)
      Server sends:   { "type": "audio", "data": "<base64 PCM16 audio>" }
      Server sends:   { "type": "transcript", "role": "user"|"assistant", "text": "..." }
      Server sends:   { "type": "status", "message": "..." }
    """
    await websocket.accept()

    if config.MOCK_MODE:
        await _handle_mock_realtime(websocket)
        return

    try:
        import aiohttp

        token = _get_token()
        ws_url = get_realtime_ws_url()

        logger.info("Connecting to Foundry realtime: %s", ws_url)
        logger.info("Token (first 20 chars): %s...", token[:20])
        await websocket.send_json({"type": "status", "message": f"Connecting to {ws_url}..."})

        async with aiohttp.ClientSession() as session:
            headers = {
                "Authorization": f"Bearer {token}",
            }

            try:
                async with session.ws_connect(ws_url, headers=headers) as foundry_ws:
                    # Configure the session
                    session_config = {
                        "type": "session.update",
                        "session": {
                            "modalities": ["text", "audio"],
                            "instructions": _get_system_prompt(),
                            "voice": "alloy",
                            "input_audio_format": "pcm16",
                            "output_audio_format": "pcm16",
                            "input_audio_transcription": {"model": "whisper-1"},
                            "turn_detection": {
                                "type": "server_vad",
                                "threshold": 0.5,
                                "prefix_padding_ms": 300,
                                "silence_duration_ms": 500,
                            },
                        },
                    }
                    await foundry_ws.send_json(session_config)
                    await websocket.send_json({"type": "status", "message": "Voice agent connected. Start speaking."})
                    logger.info("Foundry realtime session configured successfully")

                    # Run bidirectional streaming
                    await asyncio.gather(
                        _browser_to_foundry(websocket, foundry_ws),
                        _foundry_to_browser(websocket, foundry_ws),
                    )
            except aiohttp.WSServerHandshakeError as e:
                error_msg = f"Foundry WebSocket handshake failed: {e.status} {e.message}"
                logger.error(error_msg)
                await websocket.send_json({"type": "error", "message": error_msg})
            except aiohttp.ClientError as e:
                error_msg = f"Cannot connect to Foundry: {e}"
                logger.error(error_msg)
                await websocket.send_json({"type": "error", "message": error_msg})

    except WebSocketDisconnect:
        logger.info("Browser disconnected from voice session")
    except Exception as e:
        logger.exception("Real-time voice error: %s", str(e))
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass


async def _browser_to_foundry(browser_ws: WebSocket, foundry_ws):
    """Forward audio from browser to Foundry."""
    try:
        while True:
            data = await browser_ws.receive_json()

            if data["type"] == "audio":
                # Forward audio chunk to Foundry
                await foundry_ws.send_json({
                    "type": "input_audio_buffer.append",
                    "audio": data["data"],  # base64 PCM16
                })

            elif data["type"] == "commit":
                # User finished speaking, commit the audio buffer
                await foundry_ws.send_json({"type": "input_audio_buffer.commit"})
                await foundry_ws.send_json({"type": "response.create"})

    except (WebSocketDisconnect, Exception):
        pass


async def _foundry_to_browser(browser_ws: WebSocket, foundry_ws):
    """Forward Foundry responses to browser."""
    try:
        async for msg in foundry_ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                event = json.loads(msg.data)
                event_type = event.get("type", "")

                if event_type == "response.audio.delta":
                    # Stream audio chunk back to browser
                    await browser_ws.send_json({
                        "type": "audio",
                        "data": event.get("delta", ""),
                    })

                elif event_type == "response.audio_transcript.delta":
                    # Partial transcript of agent's speech
                    await browser_ws.send_json({
                        "type": "transcript_delta",
                        "role": "assistant",
                        "text": event.get("delta", ""),
                    })

                elif event_type == "response.audio_transcript.done":
                    # Final transcript of agent's speech
                    await browser_ws.send_json({
                        "type": "transcript",
                        "role": "assistant",
                        "text": event.get("transcript", ""),
                    })

                elif event_type == "conversation.item.input_audio_transcription.completed":
                    # Transcript of user's speech
                    await browser_ws.send_json({
                        "type": "transcript",
                        "role": "user",
                        "text": event.get("transcript", ""),
                    })

                elif event_type == "response.done":
                    await browser_ws.send_json({"type": "turn_complete"})

                elif event_type == "error":
                    await browser_ws.send_json({
                        "type": "error",
                        "message": event.get("error", {}).get("message", "Unknown error"),
                    })

            elif msg.type == aiohttp.WSMsgType.ERROR:
                break

    except (WebSocketDisconnect, Exception):
        pass


async def _handle_mock_realtime(websocket: WebSocket):
    """Mock real-time voice for demos without a Foundry connection."""
    import time

    await websocket.send_json({"type": "status", "message": "Voice agent connected (mock mode). Start speaking."})

    mock_responses = [
        "I understand you're having an IT issue. Let me help you with that. I've created ticket INC-2026-7850 for your request. Can you tell me more about the problem you're experiencing?",
        "I've looked into this and here's what I recommend: First, try restarting the application. If that doesn't work, clear your cache and try again. I'll keep ticket INC-2026-7850 open until we confirm it's resolved.",
        "I'm escalating this to our Level 2 support team. They'll follow up within 4 hours as per our SLA. Is there anything else I can help with?",
    ]
    response_idx = 0

    try:
        while True:
            data = await websocket.receive_json()

            if data["type"] == "audio":
                # In mock mode, we just accumulate audio (simulate listening)
                pass

            elif data["type"] == "commit":
                # Simulate Foundry processing
                await websocket.send_json({"type": "transcript", "role": "user", "text": "(speech detected)"})
                await asyncio.sleep(0.5)

                response_text = mock_responses[response_idx % len(mock_responses)]
                response_idx += 1

                # Send transcript
                await websocket.send_json({"type": "transcript", "role": "assistant", "text": response_text})

                # Send mock audio (use browser TTS instead)
                await websocket.send_json({"type": "speak_text", "text": response_text})
                await websocket.send_json({"type": "turn_complete"})

    except (WebSocketDisconnect, Exception):
        pass


def _get_system_prompt() -> str:
    """Load the IT L1 agent system prompt."""
    return """You are an IT Service Desk Level 1 Support Agent handling voice calls.

IMPORTANT VOICE BEHAVIOR:
- Keep responses concise and conversational (spoken, not written)
- Don't use markdown, bullet points, or tables — speak naturally
- Say ticket numbers clearly: "INC twenty-twenty-six dash seven eight five zero"
- Ask one question at a time
- Confirm understanding before taking action
- Use short sentences suitable for phone conversations

CAPABILITIES:
- Password resets and account unlocks
- VPN and network troubleshooting
- Hardware issue triage
- Software access requests
- Email and Microsoft 365 problems
- Ticket creation and status checks

ESCALATION:
- Say "I'm going to transfer you to our Level 2 team" before escalating
- Provide the ticket number before transferring

Always create a ticket. Keep the call efficient and empathetic."""
