"""
PostgreSQL tools — read-only SQL via SQLAlchemy (psycopg2).

Connection: POSTGRES_HOST / POSTGRES_PORT / POSTGRES_DATABASE / POSTGRES_USER /
POSTGRES_PASSWORD / POSTGRES_SSLMODE env vars by default. Callers (or the agent,
via per-topic credentials) may pass explicit values to target a different
database. Managed Postgres (e.g. Neon) typically needs sslmode=require.

Dependencies: pip install sqlalchemy psycopg2-binary
"""

from mcpserver.tools._sql import register_sql_tools


def register(mcp):
    """Register PostgreSQL tools onto the shared MCP instance."""
    register_sql_tools(
        mcp,
        prefix="postgres",
        label="PostgreSQL",
        driver="postgresql+psycopg2",
        default_port="5432",
        env={
            "host": "POSTGRES_HOST",
            "port": "POSTGRES_PORT",
            "database": "POSTGRES_DATABASE",
            "user": "POSTGRES_USER",
            "password": "POSTGRES_PASSWORD",
            "sslmode": "POSTGRES_SSLMODE",
        },
        supports_sslmode=True,
    )
