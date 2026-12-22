"""읽기 전용 MCP 서버 (부록 N). 같은 프로세스에서 서버에 연결한다. LLM을 부르지 않는다."""

import asyncio
import json

import pytest

pytest.importorskip("mcp", reason="pip install -r requirements-appendix.txt")

from mcp import Client  # noqa: E402

from integrations.mcp_server.check import REFUSED, digest  # noqa: E402
from integrations.mcp_server.server import server  # noqa: E402


def call(tool: str, /, **arguments) -> dict:
    async def go():
        async with Client(server) as client:
            return json.loads((await client.call_tool(tool, arguments)).content[0].text)
    return asyncio.run(go())


def test_every_tool_is_marked_read_only():
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools
    tools = asyncio.run(go())
    assert {tool.name for tool in tools} == {"search_definitions", "describe_object", "get_metric", "run_select"}
    assert all(tool.annotations.read_only_hint for tool in tools)


@pytest.mark.parametrize("sql", REFUSED.values(), ids=REFUSED.keys())
def test_boundary_is_enforced_by_the_server(sql):
    before = digest()
    assert not call("run_select", sql=sql)["ok"]
    assert digest() == before


def test_metric_refuses_products_outside_its_scope():
    assert call("get_metric", name="available_stock", key="P-MN-27", date="2027-03-08")["value"] == 4
    refused = call("get_metric", name="available_stock", key="P-DK-01")
    assert not refused["ok"] and refused["error"]["code"] == "NOT_APPLICABLE"
