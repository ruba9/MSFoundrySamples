"""
Middleware Bridge: Genesys Bot Connector ↔ Azure AI Foundry Agent

Translates between Genesys Bot Connector message format and Azure AI Foundry
Agent API. In production, this runs as an Azure Function or App Service.
"""

import logging
import time

import config

logger = logging.getLogger(__name__)

# Thread mapping: Genesys conversationId → Foundry thread_id
_thread_map: dict[str, str] = {}


def _get_foundry_client():
    """Initialize the Foundry Agent client (lazy, singleton-like)."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    return AIProjectClient(
        credential=DefaultAzureCredential(),
        endpoint=config.FOUNDRY_ENDPOINT,
        api_version="2025-05-01",
    )


def _get_or_create_thread(client, conversation_id: str) -> str:
    """Map a Genesys conversation to a Foundry agent thread."""
    if conversation_id in _thread_map:
        return _thread_map[conversation_id]

    thread = client.agents.threads.create()
    _thread_map[conversation_id] = thread.id
    logger.info("Created Foundry thread %s for conversation %s", thread.id, conversation_id)
    return thread.id


def process_message_live(bot_connector_request: dict) -> dict:
    """
    Process a Genesys Bot Connector request through a real Foundry agent.

    Args:
        bot_connector_request: Genesys Bot Connector payload with text, conversationId, etc.

    Returns:
        Genesys Bot Connector response dict with type, text, confidence.
    """
    user_text = bot_connector_request.get("text", "").strip()
    conversation_id = bot_connector_request.get("conversationId", "")

    if not user_text:
        return {"type": "Normal", "text": "I didn't catch that. Could you rephrase?", "confidence": 0.5}

    try:
        client = _get_foundry_client()
        thread_id = _get_or_create_thread(client, conversation_id)

        # Send user message to Foundry agent
        client.agents.messages.create(
            thread_id=thread_id,
            role="user",
            content=user_text,
        )

        # Run the agent
        run = client.agents.runs.create_and_process(
            thread_id=thread_id,
            agent_id=config.FOUNDRY_AGENT_ID,
        )

        if run.status != "completed":
            logger.warning("Agent run status: %s", run.status)
            return {
                "type": "Transfer",
                "text": "Let me connect you with a live agent for further assistance.",
                "confidence": 0.3,
                "transferTarget": "LiveAgentQueue",
            }

        # Get the agent's reply
        messages = client.agents.messages.list(thread_id=thread_id)
        agent_reply = messages.data[0].content[0].text.value

        # Check if agent wants to hand off
        handoff_phrases = ["transfer to agent", "speak to a human", "connect you with"]
        if any(phrase in agent_reply.lower() for phrase in handoff_phrases):
            return {
                "type": "Transfer",
                "text": agent_reply,
                "confidence": 0.9,
                "transferTarget": "LiveAgentQueue",
            }

        return {"type": "Normal", "text": agent_reply, "confidence": 1.0}

    except Exception as e:
        logger.exception("Error calling Foundry agent")
        return {
            "type": "Transfer",
            "text": "I'm experiencing a technical issue. Let me connect you with a live agent.",
            "confidence": 0.1,
            "transferTarget": "LiveAgentQueue",
        }


def process_message_mock(bot_connector_request: dict) -> dict:
    """
    Mock processor for demos without a real Foundry agent.
    Simulates an IT Level 1 ticketing support agent.
    """
    user_text = bot_connector_request.get("text", "").strip().lower()

    # Simulate processing delay
    time.sleep(0.5)

    # IT L1 support scenarios
    if any(w in user_text for w in ["password", "reset", "locked", "unlock", "can't log"]):
        return {
            "type": "Normal",
            "text": "I can help you with that. I've initiated a password reset for your account. You'll receive an email at your registered address with a reset link (valid for 15 minutes). If you don't receive it within 5 minutes, please check your spam folder.\n\n🎫 Ticket Created: INC-2026-7841\nPriority: Medium\nCategory: Access Management - Password Reset\nSLA: 30 minutes",
            "confidence": 0.95,
        }

    if any(w in user_text for w in ["vpn", "connect", "remote", "network"]):
        return {
            "type": "Normal",
            "text": "Let me help troubleshoot your VPN issue. Please try these steps:\n\n1. Disconnect and reconnect your VPN client\n2. Clear DNS cache: open CMD → type `ipconfig /flushdns`\n3. Restart your VPN client application\n4. If using GlobalProtect, try switching to the backup gateway\n\nIf these steps don't resolve it, I'll escalate to the network team.\n\n🎫 Ticket Created: INC-2026-7842\nPriority: High\nCategory: Network - VPN Connectivity",
            "confidence": 0.92,
        }

    if any(w in user_text for w in ["software", "install", "application", "access", "license", "permission"]):
        return {
            "type": "Normal",
            "text": "I can submit a software access request for you. To proceed, I need:\n\n1. Which application/software do you need?\n2. Your business justification (brief)\n3. Your manager's name for approval routing\n\nOnce submitted, standard software requests are fulfilled within 24 hours. Requests requiring additional licenses may take 2-3 business days.\n\n🎫 Ticket Created: INC-2026-7843\nPriority: Low\nCategory: Software - Access Request",
            "confidence": 0.90,
        }

    if any(w in user_text for w in ["email", "outlook", "teams", "calendar", "microsoft 365", "m365"]):
        return {
            "type": "Normal",
            "text": "I'll help you with your email/Microsoft 365 issue. Let me check the service status...\n\n✅ Exchange Online: Operational\n✅ Microsoft Teams: Operational\n✅ SharePoint: Operational\n\nSince services are running normally, please try:\n1. Sign out and sign back in\n2. Clear your Outlook cache (File → Account Settings → clear offline items)\n3. Try accessing via browser at outlook.office365.com\n\n🎫 Ticket Created: INC-2026-7844\nPriority: Medium\nCategory: Collaboration - M365 Issue",
            "confidence": 0.88,
        }

    if any(w in user_text for w in ["printer", "print", "scanning", "scan"]):
        return {
            "type": "Normal",
            "text": "Let me help with your printer issue. Here are some quick fixes:\n\n1. Verify the printer is powered on and connected to the network\n2. Remove and re-add the printer: Settings → Printers → Remove → Add\n3. Restart the Print Spooler service: `services.msc` → Print Spooler → Restart\n4. Check for paper jams or low toner\n\nIf the issue persists, I'll dispatch a technician to your floor.\n\n🎫 Ticket Created: INC-2026-7845\nPriority: Low\nCategory: Hardware - Printer",
            "confidence": 0.85,
        }

    if any(w in user_text for w in ["laptop", "computer", "slow", "frozen", "crash", "blue screen", "hardware"]):
        return {
            "type": "Normal",
            "text": "I'm sorry you're experiencing hardware issues. Let me log this and get you help:\n\n**Immediate steps:**\n1. Save any open work\n2. Restart your device (hold power button 10 sec if frozen)\n3. If blue screen: note the error code shown\n\nIf the issue recurs after restart, we can schedule a hardware diagnostic or arrange a replacement device.\n\n🎫 Ticket Created: INC-2026-7846\nPriority: High\nCategory: Hardware - Workstation Issue\nSLA: 4 hours (business critical)",
            "confidence": 0.90,
        }

    if any(w in user_text for w in ["new employee", "onboarding", "new hire", "new joiner", "setup"]):
        return {
            "type": "Normal",
            "text": "Welcome aboard! I'll initiate the new employee IT setup process:\n\n✅ Active Directory account creation\n✅ Email provisioning\n✅ Microsoft 365 license assignment\n✅ Standard software package deployment\n⏳ Hardware assignment (laptop + peripherals)\n\nYour manager will receive a confirmation once everything is ready. Typical setup takes 4-8 hours.\n\n🎫 Ticket Created: INC-2026-7847\nPriority: Medium\nCategory: Onboarding - New Employee Setup",
            "confidence": 0.95,
        }

    if any(w in user_text for w in ["status", "ticket", "update", "check", "inc-"]):
        return {
            "type": "Normal",
            "text": "Here's a summary of your recent tickets:\n\n| Ticket | Issue | Status | Updated |\n|--------|-------|--------|----------|\n| INC-2026-7839 | VPN timeout | ✅ Resolved | Jul 16 |\n| INC-2026-7835 | Software request - Visio | ⏳ Pending approval | Jul 15 |\n| INC-2026-7841 | Password reset | ✅ Resolved | Today |\n\nWould you like details on any specific ticket?",
            "confidence": 0.92,
        }

    if any(w in user_text for w in ["agent", "human", "escalate", "speak to", "transfer", "supervisor"]):
        return {
            "type": "Transfer",
            "text": "I'll connect you with a Level 2 support technician right away. Please stay on the line.",
            "confidence": 1.0,
            "transferTarget": "L2_Support_Queue",
        }

    # Default - general IT help
    return {
        "type": "Normal",
        "text": f"I'm your IT Support assistant. I can help with:\n\n• 🔑 Password resets & account access\n• 🌐 VPN & network connectivity\n• 💻 Hardware issues (laptop, printer)\n• 📧 Email & Microsoft 365 problems\n• 📦 Software installation requests\n• 👤 New employee onboarding\n• 📋 Ticket status checks\n\nPlease describe your issue and I'll create a ticket and help resolve it.",
        "confidence": 0.6,
    }


def process_message(bot_connector_request: dict) -> dict:
    """Route to live or mock processor based on config."""
    if config.MOCK_MODE:
        return process_message_mock(bot_connector_request)
    return process_message_live(bot_connector_request)


def cleanup_conversation(conversation_id: str):
    """Remove thread mapping when a conversation ends."""
    _thread_map.pop(conversation_id, None)
