"""
MySQL tools — read-only SQL via SQLAlchemy (PyMySQL).

Connection: MYSQL_HOST / MYSQL_PORT / MYSQL_DATABASE / MYSQL_USER /
MYSQL_PASSWORD env vars by default. Callers (or the agent, via per-topic
credentials) may pass explicit values to target a different database.

Dependencies: pip install sqlalchemy pymysql
"""

from mcpserver.tools._sql import register_sql_tools


def register(mcp):
    """Register MySQL tools onto the shared MCP instance."""
    register_sql_tools(
        mcp,
        prefix="mysql",
        label="MySQL",
        driver="mysql+pymysql",
        default_port="3306",
        env={
            "host": "MYSQL_HOST",
            "port": "MYSQL_PORT",
            "database": "MYSQL_DATABASE",
            "user": "MYSQL_USER",
            "password": "MYSQL_PASSWORD",
            "sslmode": "MYSQL_SSLMODE",
        },
        supports_sslmode=False,
    )
