"""
Shared helpers for the database MCP tool modules.

Not an app module (leading underscore) — it is imported by the per-database
modules, not registered in the APPS registry.
"""

import json
import re

# Matches single-line (--) and multi-line (/* */) SQL comments so they can be
# stripped before checking the leading keyword.
_SQL_COMMENTS = re.compile(r"(--[^\n]*|/\*.*?\*/)", re.DOTALL)

# Default read-only statement keywords (broad SQL surface). DynamoDB PartiQL
# passes a narrower allowed set.
_DEFAULT_READ_ONLY = ("SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN")


def assert_read_only(query: str, allowed=_DEFAULT_READ_ONLY) -> None:
    """Raise ValueError unless *query* starts with a read-only keyword.

    A lightweight guard, consistent with the Snowflake tool. The real protection
    is connecting with least-privilege (read-only) credentials.
    """
    body = _SQL_COMMENTS.sub("", query).strip()
    words = body.split()
    first = words[0].upper() if words else ""
    if first not in {a.upper() for a in allowed}:
        raise ValueError(
            f"Only read-only statements are allowed ({', '.join(allowed)}). Got: {first!r}"
        )


def dump(obj) -> str:
    """Serialize a tool result to a compact-ish JSON string (dates -> str)."""
    return json.dumps(obj, indent=2, default=str)
