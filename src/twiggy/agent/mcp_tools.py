"""Genie's tools: the service's own /mcp, over HTTP, as the user (research R2, R3).

Genie gets no shortcut to the service: each turn opens one MCP client with the user's own bearer
token, so every call passes the same authentication and user scoping as an outside client.
`langchain-mcp-adapters` is not used: it does not work with mcp 2.x (research R2).
"""

import json
from contextlib import asynccontextmanager

import httpx2
from langchain_core.tools import StructuredTool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from twiggy import config

HIDDEN = {"place_order"}  # only code places an order, never the model (FR-003, FR-005)


def http_client(token: str) -> httpx2.AsyncClient:
    """Replaced in tests by a client on the in-process app (no port needed)."""
    return httpx2.AsyncClient(headers={"authorization": f"Bearer {token}"}, timeout=30)


@asynccontextmanager
async def session(token: str):
    async with (
        http_client(token) as http,
        streamable_http_client(config.GENIE_MCP_URL, http_client=http) as (read, write, *_),
        ClientSession(read, write) as mcp,
    ):
        await mcp.initialize()
        yield mcp


async def call(mcp: ClientSession, name: str, args: dict) -> dict:
    """A tool's structured result, or {"error": {"code", "message"}}."""
    result = await mcp.call_tool(name, args)
    if result.structured_content is not None:
        return result.structured_content  # a success, or our refusal with its code
    text = result.content[0].text if result.content else "invalid input"
    return {"error": {"code": "invalid_input", "message": text}}  # rejected by the input schema


async def model_tools(mcp: ClientSession) -> list[StructuredTool]:
    """Every tool except place_order, as LangChain tools whose schema is the tool's own."""

    def wrap(tool) -> StructuredTool:
        async def run(**kwargs) -> str:
            return json.dumps(await call(mcp, tool.name, kwargs))

        return StructuredTool.from_function(
            coroutine=run,
            name=tool.name,
            description=tool.description,
            args_schema=tool.input_schema,
        )

    return [wrap(t) for t in (await mcp.list_tools()).tools if t.name not in HIDDEN]


async def place(token: str, confirmation_id: str) -> dict:
    """Placing is code's job, after the yes check (FR-005); the model never has this tool."""
    async with session(token) as mcp:
        return await call(mcp, "place_order", {"confirmation_id": confirmation_id})


async def preview(token: str) -> dict:
    """A fresh preview of the same cart, when the open one expired or the cart changed."""
    async with session(token) as mcp:
        return await call(mcp, "preview_order", {})
