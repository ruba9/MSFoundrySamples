"""Focused escalation test: exercises the same GenesysClient path the voice agent uses."""
import asyncio
import json

import httpx

from app.genesys import genesys

BASE = "http://127.0.0.1:8081"


async def main() -> None:
    before = httpx.get(f"{BASE}/api/v2/mock/cases").json()["total"]
    print(f"Cases before: {before}")

    case = await genesys.create_support_case(
        summary="VPN keeps dropping with error 809, cannot connect to corporate network",
        customer_name="Ruba Test",
        priority="high",
        language="en",
        phone="+15551234567",
    )
    print("Escalation result:")
    print(json.dumps(case, indent=2))

    after = httpx.get(f"{BASE}/api/v2/mock/cases").json()
    print(f"Cases after: {after['total']}")
    print("Recorded case:")
    print(json.dumps(after["cases"][-1], indent=2, ensure_ascii=False))

    ok = bool(case.get("case_id")) and after["total"] == before + 1
    print("\nESCALATION TEST:", "PASS" if ok else "FAIL")


if __name__ == "__main__":
    asyncio.run(main())
