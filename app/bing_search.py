"""Web search grounded with Bing via the Foundry Grounding-with-Bing connection.

A lightweight helper agent (created once, reused) runs the Bing grounding tool.
Requires an Azure login (DefaultAzureCredential) with access to the Foundry
project. Failures degrade gracefully so the voice agent never crashes.
"""
from __future__ import annotations

import threading

from . import config

_lock = threading.Lock()
_state: dict = {"ready": False, "project": None, "agents": None, "agent_id": None, "error": None}


def _ensure_agent() -> None:
    if _state["ready"] or _state["error"]:
        return
    with _lock:
        if _state["ready"] or _state["error"]:
            return
        try:
            from azure.ai.projects import AIProjectClient
            from azure.ai.agents.models import BingGroundingTool
            from azure.identity import DefaultAzureCredential

            cred = DefaultAzureCredential()
            project = AIProjectClient(
                endpoint=config.FOUNDRY_PROJECT_ENDPOINT, credential=cred
            )
            conn = project.connections.get(name=config.BING_CONNECTION_NAME)
            bing = BingGroundingTool(connection_id=conn.id)
            agents = project.agents
            agent = agents.create_agent(
                model=config.BING_AGENT_MODEL,
                name="genysis-web-search",
                instructions=(
                    "You are a web search helper. Use Bing grounding to answer the "
                    "query with current, factual information. Reply in the same "
                    "language as the query. Keep the answer under 120 words and cite "
                    "sources inline."
                ),
                tools=bing.definitions,
            )
            _state.update(
                {"project": project, "agents": agents, "agent_id": agent.id, "ready": True}
            )
        except Exception as exc:  # noqa: BLE001
            _state["error"] = str(exc)


def _run_query(query: str) -> str:
    agents = _state["agents"]
    thread = agents.threads.create()
    agents.messages.create(thread_id=thread.id, role="user", content=query)
    run = agents.runs.create_and_process(thread_id=thread.id, agent_id=_state["agent_id"])
    if run.status == "failed":
        return f"Web search failed: {getattr(run, 'last_error', 'unknown error')}"
    text_parts: list[str] = []
    for msg in agents.messages.list(thread_id=thread.id):
        if msg.role == "assistant":
            for item in msg.content:
                if getattr(item, "type", None) == "text":
                    text_parts.append(item.text.value)
    return "\n".join(text_parts).strip() or "No results found."


def web_search(query: str) -> str:
    """Synchronous Bing-grounded web search. Safe to call from a thread."""
    _ensure_agent()
    if _state["error"]:
        return (
            "Web search is currently unavailable "
            f"({_state['error']}). Proceeding without live web results."
        )
    try:
        return _run_query(query)
    except Exception as exc:  # noqa: BLE001
        return f"Web search error: {exc}"
