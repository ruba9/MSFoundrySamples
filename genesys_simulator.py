"""
Genesys Cloud Bot Connector Simulator

Mimics the Genesys Bot Connector API behavior so you can demo the integration
without a real Genesys environment. In production, this is replaced by Genesys Cloud.
"""

import uuid
import time
from dataclasses import dataclass, field, asdict


@dataclass
class GenesysMessage:
    """Represents a message in Genesys Bot Connector format."""
    text: str
    conversation_id: str
    bot_session_id: str
    channel: str = "webmessaging"
    language: str = "en-us"
    participant_id: str = ""
    timestamp: str = ""

    def to_bot_connector_request(self) -> dict:
        """Format as Genesys Bot Connector inbound request payload."""
        return {
            "text": self.text,
            "conversationId": self.conversation_id,
            "botSessionId": self.bot_session_id,
            "channel": self.channel,
            "language": self.language,
            "participantId": self.participant_id,
            "parameters": {},
        }


@dataclass
class GenesysBotResponse:
    """Represents a Bot Connector response."""
    text: str
    response_type: str = "Normal"  # Normal, Disconnect, Transfer
    confidence: float = 1.0
    transfer_target: str = ""

    def to_dict(self) -> dict:
        result = {
            "type": self.response_type,
            "text": self.text,
            "confidence": self.confidence,
        }
        if self.response_type == "Transfer" and self.transfer_target:
            result["transferTarget"] = self.transfer_target
        return result


@dataclass
class GenesysConversation:
    """Tracks a simulated Genesys conversation."""
    conversation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    bot_session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    participant_id: str = field(default_factory=lambda: f"participant-{uuid.uuid4().hex[:8]}")
    state: str = "bot"  # bot | agent | disconnected
    queue: str = "CustomerSupport"
    messages: list = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def add_customer_message(self, text: str) -> GenesysMessage:
        msg = GenesysMessage(
            text=text,
            conversation_id=self.conversation_id,
            bot_session_id=self.bot_session_id,
            participant_id=self.participant_id,
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )
        self.messages.append({"role": "customer", "text": text, "timestamp": msg.timestamp})
        return msg

    def add_bot_response(self, response: GenesysBotResponse):
        self.messages.append({
            "role": "bot",
            "text": response.text,
            "type": response.response_type,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })
        if response.response_type == "Disconnect":
            self.state = "disconnected"
        elif response.response_type == "Transfer":
            self.state = "agent"


class GenesysSimulator:
    """
    Simulates Genesys Cloud CX Bot Connector.

    In production, Genesys Cloud sends POST requests to your middleware
    webhook URL. This simulator generates those same payloads locally.
    """

    def __init__(self):
        self.conversations: dict[str, GenesysConversation] = {}

    def start_conversation(self, queue: str = "CustomerSupport") -> GenesysConversation:
        conv = GenesysConversation(queue=queue)
        self.conversations[conv.conversation_id] = conv
        return conv

    def get_conversation(self, conversation_id: str) -> GenesysConversation | None:
        return self.conversations.get(conversation_id)

    def send_customer_message(self, conversation_id: str, text: str) -> dict:
        conv = self.conversations.get(conversation_id)
        if not conv:
            raise ValueError(f"Conversation {conversation_id} not found")
        if conv.state == "disconnected":
            raise ValueError("Conversation has ended")

        msg = conv.add_customer_message(text)
        return msg.to_bot_connector_request()

    def receive_bot_response(self, conversation_id: str, response_data: dict) -> GenesysBotResponse:
        conv = self.conversations.get(conversation_id)
        if not conv:
            raise ValueError(f"Conversation {conversation_id} not found")

        response = GenesysBotResponse(
            text=response_data.get("text", ""),
            response_type=response_data.get("type", "Normal"),
            confidence=response_data.get("confidence", 1.0),
            transfer_target=response_data.get("transferTarget", ""),
        )
        conv.add_bot_response(response)
        return response

    def get_interaction_log(self, conversation_id: str) -> list[dict]:
        conv = self.conversations.get(conversation_id)
        if not conv:
            return []
        return conv.messages.copy()

    def list_active_conversations(self) -> list[dict]:
        return [
            {
                "conversationId": c.conversation_id,
                "state": c.state,
                "queue": c.queue,
                "messageCount": len(c.messages),
            }
            for c in self.conversations.values()
            if c.state != "disconnected"
        ]
