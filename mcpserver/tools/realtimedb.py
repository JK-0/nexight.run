"""
Firebase Realtime Database tools — read-only, via the REST API.

The Realtime DB is a single JSON tree with no query language; "querying" is a
path plus simple orderBy/equalTo filters. Explore with list_rtdb_keys (shallow)
before fetching a subtree, to avoid downloading large nodes.

Connection: REALTIMEDB_URL (e.g. https://<db>.firebaseio.com) plus a service
account via REALTIMEDB_SERVICE_ACCOUNT_JSON (inline JSON) env var by default.

Dependencies: pip install google-auth requests
"""

import json
import os

from mcpserver.tools._common import dump

_SCOPES = [
    "https://www.googleapis.com/auth/firebase.database",
    "https://www.googleapis.com/auth/userinfo.email",
]


def _token(service_account_json="") -> str:
    """Mint a short-lived OAuth2 access token from the credentials."""

    from google.auth.transport.requests import Request

    sa = service_account_json or os.getenv("REALTIMEDB_SERVICE_ACCOUNT_JSON", "")
    info = json.loads(sa) if isinstance(sa, str) else sa
    cred_type = info.get("type", "")
    if cred_type == "authorized_user":
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_info(info)
    else:
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_info(info, scopes=_SCOPES)
    creds.refresh(Request())
    return creds.token


def _get(database_url: str, path: str, token: str, params=None):
    """GET a node (or filtered children) from the Realtime DB REST endpoint."""
    import requests

    base = (database_url or os.getenv("REALTIMEDB_URL", "")).rstrip("/")
    path = path.strip("/")
    url = f"{base}/{path}.json" if path else f"{base}/.json"
    resp = requests.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params=params or {},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()


def register(mcp):
    """Register Realtime Database tools onto the shared MCP instance."""

    @mcp.tool()
    def list_rtdb_keys(path: str = "", database_url="", service_account_json="") -> str:
        """List the child keys at a path (shallow) — explore the tree without downloading it.

        Args:
            path: Node path (empty = root).
            database_url: Database URL. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        data = _get(database_url, path, _token(service_account_json), params={"shallow": "true"})
        return dump(list(data.keys()) if isinstance(data, dict) else data)

    @mcp.tool()
    def get_rtdb_path(path: str, database_url="", service_account_json="") -> str:
        """Fetch the JSON value/subtree at a path (e.g. 'users/abc123').

        Prefer list_rtdb_keys first — fetching a large subtree can be expensive. Args:
            path: Node path to fetch.
            database_url: Database URL. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        return dump(_get(database_url, path, _token(service_account_json)))

    @mcp.tool()
    def query_rtdb(path: str, order_by: str = "", equal_to: str = "", limit_to_first: int = 25, database_url="", service_account_json="") -> str:
        """Query the children of a path with a simple orderBy/equalTo filter.

        Args:
            path: Node whose children are filtered.
            order_by: Child key to order/filter on (required for equal_to).
            equal_to: Value to match on order_by. Numbers/booleans are sent as-is;
                anything else is treated as a string.
            limit_to_first: Max children to return (max 100, default 25).
            database_url: Database URL. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        limit_to_first = min(max(int(limit_to_first), 1), 100)
        params = {"limitToFirst": limit_to_first}
        if order_by:
            params["orderBy"] = json.dumps(order_by)  # RTDB requires a quoted key
            if equal_to != "":
                try:  # send 5/true/null literally; quote everything else
                    params["equalTo"] = json.dumps(json.loads(equal_to))
                except (ValueError, TypeError):
                    params["equalTo"] = json.dumps(equal_to)
        return dump(_get(database_url, path, _token(service_account_json), params=params))
