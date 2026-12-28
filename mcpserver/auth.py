"""
MCP API Key auth middleware — validates Bearer tokens against Django MCPAPIKey model.
"""

import logging
import os

from asgiref.sync import sync_to_async
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

PUBLIC_PATHS = {"/health", "/list/mcp", "/stats"}


class APIKeyAuthMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    def _validate_key(self, key: str, path: str) -> bool:
        # The app DB (Neon) drops idle connections, and this is a long-lived server
        # that can be holding a dead one. Health-check/close stale connections
        # before querying, and retry once on a fresh connection if it still trips
        # a closed connection — otherwise auth 500s with "SSL connection closed".
        from django.db import close_old_connections, connection, OperationalError, InterfaceError

        close_old_connections()
        try:
            return self._lookup_key(key, path)
        except (OperationalError, InterfaceError):
            connection.close()
            return self._lookup_key(key, path)

    def _lookup_key(self, key: str, path: str) -> bool:
        from django.utils import timezone
        from apps.db.models import MCPAPIKey

        try:
            api_key = MCPAPIKey.objects.get(key=key, is_active=True)
        except MCPAPIKey.DoesNotExist:
            return False

        parts = path.strip("/").split("/")
        if len(parts) >= 2 and parts[0] == "mcp":
            requested_app = parts[1]
            if api_key.scopes and requested_app not in api_key.scopes:
                return False

        MCPAPIKey.objects.filter(pk=api_key.pk).update(last_used_at=timezone.now())
        return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path in PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode()

        if not auth_header.startswith("Bearer "):
            response = JSONResponse(
                {"error": "Missing Authorization: Bearer <api_key> header"},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        key = auth_header[7:]
        is_valid = await sync_to_async(self._validate_key)(key, path)

        if not is_valid:
            response = JSONResponse(
                {"error": "Invalid or revoked API key"},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def wrap(app: ASGIApp) -> ASGIApp:
    enabled = os.getenv("MCP_AUTH_ENABLED", "true").lower() == "true"
    if not enabled:
        return app
    return APIKeyAuthMiddleware(app)
