"""Klient demonstracyjny MCP (stdio): wylistowanie narzedzi/zasobow/promptow i przykladowy przeplyw.
Przydatny jako zapasowy plan demo, gdy Claude Desktop nie dziala.

Uzycie:  uv run python scripts/demo_client.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


def show(title: str, result) -> None:
    text = "".join(getattr(c, "text", "") for c in result.content)
    flag = " [BLAD]" if getattr(result, "is_error", False) or getattr(result, "isError", False) else ""
    print(f"\n=== {title}{flag} ===\n{text[:1500]}")


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("Narzedzia:", [t.name for t in tools.tools])
            res = await session.list_resources()
            print("Zasoby:", [str(r.uri) for r in res.resources])
            tpl = await session.list_resource_templates()
            print("Szablony zasobow:", [str(t.uri_template) for t in tpl.resource_templates])
            pr = await session.list_prompts()
            print("Prompty:", [p.name for p in pr.prompts])

            show("search_venues", await session.call_tool("search_venues", {"city": "Warszawa", "guests_count": 120}))
            show(
                "calculate_event_cost (rabat 12% => blokada)",
                await session.call_tool(
                    "calculate_event_cost",
                    {"venue_id": "V-WAW-01", "guests_count": 100, "catering_tier": "standard", "tech_package": "basic", "discount": 12},
                ),
            )
            show("validate_event_policy", await session.call_tool("validate_event_policy", {"guests_count": 200, "total_cost": 120000, "discount": 5, "margin_pct": 25}))
            show(
                "export_event_offer (zgodna oferta)",
                await session.call_tool(
                    "export_event_offer",
                    {"offer_data": {"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                                    "discount": 0, "contact": "CU42", "event_name": "Konferencja GreenEnergy 2027"}, "format": "pdf"},
                ),
            )
            show(
                "export_event_offer (rabat 15% => odmowa, brak zgody managera)",
                await session.call_tool(
                    "export_event_offer",
                    {"offer_data": {"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                                    "discount": 15, "contact": "CU42"}, "format": "pdf"},
                ),
            )
            contact = await session.read_resource("contacts://42")
            print("\n=== contacts://42 ===\n", contact.contents[0].text)


if __name__ == "__main__":
    asyncio.run(main())
