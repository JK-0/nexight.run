"""
Nexight MCP Server — per-app endpoints under /mcp/<system>.

Each enabled app gets its own FastMCP instance and endpoint.
A FastAPI root serves common routes (/health, /stats, /list/mcp).
Runs within Django context for DB access (API key auth).
"""

import os
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Mount

from mcpserver.tools import APPS

_transport_security = TransportSecuritySettings(enable_dns_rebinding_protection=False)


def create_app(enabled_apps: list[str] | None = None) -> FastAPI:
    if enabled_apps is None:
        enabled_apps = [
            a.strip()
            for a in os.getenv(
                "MCP_APPS",
                "snowflake,jira,cloudwatch,tableau,azuresql,bigquery,cosmosdb,mongodb,dynamodb,firestore,realtimedb,postgres,mysql,qdrant",
            ).split(",")
            if a.strip()
        ]

    for app_name in enabled_apps:
        if app_name not in APPS:
            raise RuntimeError(f"Unknown app '{app_name}'. Available: {sorted(APPS)}")

    app_mcps: dict[str, FastMCP] = {}
    for app_name in enabled_apps:
        app_mcp = FastMCP(
            f"nexight-{app_name}",
            instructions=f"MCP server for {app_name} tools.",
            transport_security=_transport_security,
        )
        APPS[app_name].register(app_mcp)
        app_mcps[app_name] = app_mcp

    sub_apps = {name: m.streamable_http_app() for name, m in app_mcps.items()}

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            for m in app_mcps.values():
                await stack.enter_async_context(m.session_manager.run())
            yield

    fastapi_app = FastAPI(title="Nexight MCP Server", lifespan=lifespan)

    @fastapi_app.get("/health")
    async def health_check():
        return JSONResponse({"status": "ok", "apps": enabled_apps})

    @fastapi_app.get("/stats")
    async def stats():
        result = {}
        for name, m in app_mcps.items():
            tools = m._tool_manager.list_tools()
            result[name] = {"tool_count": len(tools), "tools": [t.name for t in tools]}
        return result

    @fastapi_app.get("/list/mcp")
    async def list_mcp():
        return {"endpoints": [{"name": name, "path": f"/mcp/{name}"} for name in app_mcps]}

    for name, sub_app in sub_apps.items():
        fastapi_app.router.routes.append(Mount(f"/mcp/{name}", app=sub_app))

    return fastapi_app
