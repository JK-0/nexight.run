"""
Shared SQLAlchemy-backed tool builder for relational MCP apps (PostgreSQL, MySQL).

register_sql_tools() attaches four read-only tools (query / list tables /
describe table / sample) to an MCP instance for a given dialect. Tool names are
prefixed per app (run_postgres_query, run_mysql_query, …) so they stay unique
when several database apps are enabled in the same topic.

Not an app module (leading underscore) — imported by postgres.py / mysql.py.
"""

import os
from urllib.parse import quote_plus

from mcpserver.tools._common import assert_read_only, dump

# Cache SQLAlchemy engines by URL across calls. The MCP server is long-lived, so
# the connection pool stays warm — without this, each tool call opens a fresh
# connection (a multi-round-trip TLS+auth handshake that dominates latency to a
# remote DB). pool_pre_ping replaces connections the DB dropped (e.g. Neon
# auto-suspend); pool_recycle avoids handing out connections gone stale.
_ENGINES = {}


def _cached_engine(url):
    from sqlalchemy import create_engine

    engine = _ENGINES.get(url)
    if engine is None:
        engine = create_engine(url, pool_pre_ping=True, pool_recycle=300)
        _ENGINES[url] = engine
    return engine


def register_sql_tools(mcp, *, prefix, label, driver, default_port, env, supports_sslmode=False):
    """Register read-only SQL tools for one relational dialect.

    Args:
        prefix: tool-name prefix, e.g. 'postgres' -> run_postgres_query.
        label: human label used in tool descriptions, e.g. 'PostgreSQL'.
        driver: SQLAlchemy URL scheme, e.g. 'postgresql+psycopg2'.
        default_port: port used when none is supplied.
        env: maps {host,port,database,user,password,sslmode} -> env var names.
        supports_sslmode: append ?sslmode=… to the URL (PostgreSQL only).
    """

    def _engine(host, port, database, user, password, sslmode):
        host = host or os.getenv(env["host"], "")
        port = port or os.getenv(env["port"], "") or default_port
        database = database or os.getenv(env["database"], "")
        user = user or os.getenv(env["user"], "")
        password = password or os.getenv(env["password"], "")
        url = f"{driver}://{quote_plus(user)}:{quote_plus(password)}@{host}:{port}/{database}"
        if supports_sslmode:
            sslmode = sslmode or os.getenv(env["sslmode"], "")
            if sslmode:
                url += f"?sslmode={sslmode}"
        return _cached_engine(url)

    def run_query(sql: str, host="", port="", database="", user="", password="", sslmode="") -> str:
        assert_read_only(sql)
        from sqlalchemy import text

        engine = _engine(host, port, database, user, password, sslmode)
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            cols = list(result.keys())
            rows = [dict(zip(cols, r)) for r in result.fetchmany(500)]
        return dump({"columns": cols, "rows": rows, "row_count": len(rows)})

    def list_tables(host="", port="", database="", user="", password="", sslmode="") -> str:
        from sqlalchemy import inspect

        insp = inspect(_engine(host, port, database, user, password, sslmode))
        return dump(insp.get_table_names())

    def describe_table(table_name: str, host="", port="", database="", user="", password="", sslmode="") -> str:
        from sqlalchemy import inspect

        insp = inspect(_engine(host, port, database, user, password, sslmode))
        cols = [
            {"name": c["name"], "type": str(c["type"]), "nullable": c.get("nullable", True)}
            for c in insp.get_columns(table_name)
        ]
        return dump(cols)

    def get_sample(table_name: str, num_rows: int = 10, host="", port="", database="", user="", password="", sslmode="") -> str:
        from sqlalchemy import text

        num_rows = min(max(int(num_rows), 1), 100)
        engine = _engine(host, port, database, user, password, sslmode)
        with engine.connect() as conn:
            result = conn.execute(text(f"SELECT * FROM {table_name} LIMIT :n"), {"n": num_rows})
            cols = list(result.keys())
            rows = [dict(zip(cols, r)) for r in result.fetchall()]
        return dump({"columns": cols, "rows": rows, "row_count": len(rows)})

    creds = (
        f"host/port/database/user/password: {label} connection details. "
        "Leave empty to use the server's default connection."
    )
    mcp.tool(
        name=f"run_{prefix}_query",
        description=f"Run a read-only SQL query (SELECT/WITH) on {label}; returns up to 500 rows as JSON. {creds}",
    )(run_query)
    mcp.tool(
        name=f"list_{prefix}_tables",
        description=f"List tables in the {label} database. {creds}",
    )(list_tables)
    mcp.tool(
        name=f"describe_{prefix}_table",
        description=f"Describe a {label} table's columns (name, type, nullable). {creds}",
    )(describe_table)
    mcp.tool(
        name=f"get_{prefix}_sample",
        description=f"Return up to num_rows (max 100) sample rows from a {label} table. {creds}",
    )(get_sample)
