"""Tool (function-calling) definitions and dispatch for the voice agent."""
from __future__ import annotations

import asyncio
import json

from . import bing_search
from .genesys import genesys
from .kb import kb

# Schemas advertised to the realtime model in session.update -> tools[]
TOOL_DEFS = [
    {
        "type": "function",
        "name": "search_knowledge_base",
        "description": (
            "Search the internal multilingual (English/Arabic) ticketing knowledge "
            "base for troubleshooting steps and solutions. Always call this before "
            "answering a support question."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The user's issue described as a search query.",
                },
                "language": {
                    "type": "string",
                    "enum": ["en", "ar"],
                    "description": "Language of the caller so results match.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "web_search",
        "description": (
            "Search the public web (grounded with Bing) for information that is not "
            "in the internal knowledge base, such as vendor status pages or current "
            "product documentation."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The web search query."}
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "create_support_case",
        "description": (
            "Escalate to a human agent by creating a support case / callback in "
            "Genesys Cloud. Use only when the issue cannot be resolved by self-service "
            "or the caller explicitly asks for a human."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "Short summary of the issue."},
                "customer_name": {"type": "string"},
                "priority": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "urgent"],
                },
                "language": {"type": "string", "enum": ["en", "ar"]},
                "phone": {"type": "string", "description": "Callback number if provided."},
            },
            "required": ["summary", "customer_name"],
        },
    },
]


async def dispatch(name: str, args: dict) -> str:
    """Execute a tool call and return a JSON string result."""
    try:
        if name == "search_knowledge_base":
            results = await asyncio.to_thread(
                kb.search, args["query"], args.get("language"), 3
            )
            return json.dumps({"results": results}, ensure_ascii=False)

        if name == "web_search":
            text = await asyncio.to_thread(bing_search.web_search, args["query"])
            return json.dumps({"answer": text}, ensure_ascii=False)

        if name == "create_support_case":
            case = await genesys.create_support_case(
                summary=args["summary"],
                customer_name=args["customer_name"],
                priority=args.get("priority", "medium"),
                language=args.get("language", "en"),
                phone=args.get("phone"),
            )
            return json.dumps({"case": case}, ensure_ascii=False)

        return json.dumps({"error": f"Unknown tool: {name}"})
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
