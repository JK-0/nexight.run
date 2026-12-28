"""
Azure SQL Database (Microsoft SQL Server) tools — T-SQL, read-only.

Connection: AZURE_SQL_HOST / AZURE_SQL_PORT / AZURE_SQL_DATABASE / AZURE_SQL_USER /
AZURE_SQL_PASSWORD env vars by default. Callers (or the agent, via per-topic
credentials) may pass explicit values to target a different database.

Dependencies: pip install pymssql
"""

import os

from mcpserver.tools._common import assert_read_only, dump


def _get_conn(host="", database="", user="", password="", port=""):
    """Open a pymssql connection, falling back to env vars for empty args."""
    import pymssql

    return pymssql.connect(
        server=host or os.getenv("AZURE_SQL_HOST", ""),
        user=user or os.getenv("AZURE_SQL_USER", ""),
        password=password or os.getenv("AZURE_SQL_PASSWORD", ""),
        database=database or os.getenv("AZURE_SQL_DATABASE", ""),
        port=str(port or os.getenv("AZURE_SQL_PORT", "1433")),
        login_timeout=15,
        timeout=30,
    )


def register(mcp):
    """Register Azure SQL tools onto the shared MCP instance."""

    @mcp.tool()
    def run_azuresql_query(sql: str, host="", database="", user="", password="", port="") -> str:
        """Run a read-only T-SQL query on Azure SQL Database; returns up to 500 rows as JSON.

        Args:
            sql: A read-only T-SQL query (SELECT/WITH).
            host: Server host. Leave empty to use server default.
            database: Database name. Leave empty to use server default.
            user: Login name. Leave empty to use server default.
            password: Password. Leave empty to use server default.
            port: Port (default 1433). Leave empty to use server default.
        """
        assert_read_only(sql)
        conn = _get_conn(host, database, user, password, port)
        try:
            cur = conn.cursor(as_dict=True)
            cur.execute(sql)
            rows = cur.fetchmany(500)
            return dump({
                "columns": list(rows[0].keys()) if rows else [],
                "rows": rows,
                "row_count": len(rows),
            })
        finally:
            conn.close()

    @mcp.tool()
    def list_azuresql_tables(host="", database="", user="", password="", port="") -> str:
        """List base tables (schema + name) in the Azure SQL database.

        Args:
            host: Server host. Leave empty to use server default.
            database: Database name. Leave empty to use server default.
            user: Login name. Leave empty to use server default.
            password: Password. Leave empty to use server default.
            port: Port. Leave empty to use server default.
        """
        conn = _get_conn(host, database, user, password, port)
        try:
            cur = conn.cursor(as_dict=True)
            cur.execute(
                "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
                "WHERE TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_SCHEMA, TABLE_NAME"
            )
            return dump(cur.fetchall())
        finally:
            conn.close()

    @mcp.tool()
    def describe_azuresql_table(table_name: str, host="", database="", user="", password="", port="") -> str:
        """Describe a table's columns (name, type, nullable).

        Args:
            table_name: 'schema.table' or 'table' (defaults schema to dbo).
            host: Server host. Leave empty to use server default.
            database: Database name. Leave empty to use server default.
            user: Login name. Leave empty to use server default.
            password: Password. Leave empty to use server default.
            port: Port. Leave empty to use server default.
        """
        schema, tbl = table_name.split(".", 1) if "." in table_name else ("dbo", table_name)
        conn = _get_conn(host, database, user, password, port)
        try:
            cur = conn.cursor(as_dict=True)
            cur.execute(
                "SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_NAME = %s AND TABLE_SCHEMA = %s ORDER BY ORDINAL_POSITION",
                (tbl, schema),
            )
            return dump(cur.fetchall())
        finally:
            conn.close()

    @mcp.tool()
    def get_azuresql_sample(table_name: str, num_rows: int = 10, host="", database="", user="", password="", port="") -> str:
        """Return up to num_rows (max 100) sample rows from a table.

        Args:
            table_name: Table to sample ('schema.table' or 'table').
            num_rows: Rows to return (max 100, default 10).
            host: Server host. Leave empty to use server default.
            database: Database name. Leave empty to use server default.
            user: Login name. Leave empty to use server default.
            password: Password. Leave empty to use server default.
            port: Port. Leave empty to use server default.
        """
        num_rows = min(max(int(num_rows), 1), 100)
        conn = _get_conn(host, database, user, password, port)
        try:
            cur = conn.cursor(as_dict=True)
            cur.execute(f"SELECT TOP {num_rows} * FROM {table_name}")
            rows = cur.fetchall()
            return dump({
                "columns": list(rows[0].keys()) if rows else [],
                "rows": rows,
                "row_count": len(rows),
            })
        finally:
            conn.close()
