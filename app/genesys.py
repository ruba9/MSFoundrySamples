"""Genesys Cloud integration.

Uses the real Genesys Cloud Platform API shape (OAuth client-credentials +
/api/v2 endpoints). By default GENESYS_BASE_URL points at the local mock
(mock/genesys_mock.py) so the whole solution can be exercised end-to-end
without a real Genesys org. Point GENESYS_BASE_URL at
https://api.<region>.pure.cloud (and the token host) to go live.
"""
from __future__ import annotations

import base64
import time

import httpx

from . import config


class GenesysClient:
    def __init__(self) -> None:
        self._token: str | None = None
        self._token_exp: float = 0.0

    async def _get_token(self, client: httpx.AsyncClient) -> str:
        if self._token and time.time() < self._token_exp - 30:
            return self._token
        basic = base64.b64encode(
            f"{config.GENESYS_CLIENT_ID}:{config.GENESYS_CLIENT_SECRET}".encode()
        ).decode()
        resp = await client.post(
            f"{config.GENESYS_BASE_URL}/oauth/token",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={"grant_type": "client_credentials"},
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["access_token"]
        self._token_exp = time.time() + int(data.get("expires_in", 3600))
        return self._token

    async def create_support_case(
        self,
        summary: str,
        customer_name: str,
        priority: str = "medium",
        language: str = "en",
        phone: str | None = None,
    ) -> dict:
        """Create a callback conversation on the support queue.

        In Genesys Cloud a routed callback is the natural way to escalate an
        automated interaction to a human agent, and the returned conversation
        id acts as the case reference.
        """
        async with httpx.AsyncClient(timeout=15) as client:
            token = await self._get_token(client)
            body = {
                "queueId": config.GENESYS_QUEUE_ID,
                "callbackUserName": customer_name,
                "callbackNumbers": [phone or "+10000000000"],
                "data": {
                    "summary": summary,
                    "priority": priority,
                    "language": language,
                    "source": "genysis-voice-agent",
                },
            }
            resp = await client.post(
                f"{config.GENESYS_BASE_URL}/api/v2/conversations/callbacks",
                headers={"Authorization": f"Bearer {token}"},
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "case_id": data.get("conversation", {}).get("id") or data.get("id"),
                "queue_id": config.GENESYS_QUEUE_ID,
                "status": data.get("status", "scheduled"),
                "priority": priority,
            }

    async def get_queue(self) -> dict:
        async with httpx.AsyncClient(timeout=15) as client:
            token = await self._get_token(client)
            resp = await client.get(
                f"{config.GENESYS_BASE_URL}/api/v2/routing/queues/{config.GENESYS_QUEUE_ID}",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                await self._get_token(client)
            return True
        except Exception:
            return False


genesys = GenesysClient()
