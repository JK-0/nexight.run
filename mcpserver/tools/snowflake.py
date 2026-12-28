"""
Snowflake tools.

Connection: uses SNOWFLAKE_ACCOUNT / SNOWFLAKE_USER / SNOWFLAKE_PASSWORD /
SNOWFLAKE_WAREHOUSE / SNOWFLAKE_DATABASE / SNOWFLAKE_SCHEMA env vars by default.

When SNOWFLAKE_OAUTH_URL is set the connector uses an OAuth password-grant flow
(same as the main backend) instead of basic username/password auth.

Callers can pass explicit credentials to connect to a different Snowflake account.

Dependencies: pip install snowflake-connector-python requests
"""

import base64
import json
import os
import re
from urllib.parse import urlencode

# SQL keywords that are read-only and safe to execute.
_READ_ONLY_STMTS = re.compile(
    r"^\s*(SELECT|WITH|SHOW|DESCRIBE|DESC|EXPLAIN)\b",
    re.IGNORECASE,
)

# Matches single-line (--) and multi-line (/* */) SQL comments so they can be
# stripped before checking the first keyword.
_SQL_COMMENTS = re.compile(r"(--[^\n]*|/\*.*?\*/)", re.DOTALL)


def _assert_read_only(sql: str) -> None:
    """Raise ValueError if *sql* is not a read-only statement."""
    stripped = _SQL_COMMENTS.sub("", sql).strip()
    if not _READ_ONLY_STMTS.match(stripped):
        first_word = stripped.split()[0].upper() if stripped.split() else ""
        raise ValueError(
            f"Only read-only SQL is allowed (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN). "
            f"Got: {first_word!r}"
        )


def _get_oauth_token(
    oauth_url: str,
    client_id: str,
    client_secret: str,
    username: str,
    plain_password: str,
    role: str = "",
) -> str:
    """Fetch an OAuth access token via the password-grant flow."""
    import requests

    credentials = f"{client_id}:{client_secret}"
    auth_header = f"Basic {base64.b64encode(credentials.encode()).decode()}"

    # Snowflake OAuth expects only the local part of the email
    user_oauth = username.split("@")[0] if "@" in username else username
    scope = "session:role-any" if not role else f"session:role:{role}"

    headers = {
        "Authorization": auth_header,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    payload = urlencode({
        "grant_type": "password",
        "username": user_oauth,
        "password": plain_password,
        "scope": scope,
    })

    resp = requests.post(oauth_url, headers=headers, data=payload)
    if not resp.ok:
        raise RuntimeError(
            f"OAuth token request failed {resp.status_code}: {resp.text}"
        )
    return resp.json()["access_token"]


def _get_snowflake_connection(
    account: str = "",
    user: str = "",
    password: str = "",
    warehouse: str = "",
    database: str = "",
    schema: str = "",
    role: str = "",
    oauth_url: str = "",
    oauth_client_id: str = "",
    oauth_client_secret: str = "",
):
    """
    Build a Snowflake connection.
    Falls back to env vars when credential args are empty.

    If an OAuth URL is available (arg or SNOWFLAKE_OAUTH_URL env var) the
    connector uses authenticator='oauth' with a freshly-fetched token.
    Otherwise plain username/password auth is used.
    """
    import snowflake.connector

    _account = account or os.getenv("SNOWFLAKE_ACCOUNT", "")
    _user = user or os.getenv("SNOWFLAKE_USER", "")
    _password = password or os.getenv("SNOWFLAKE_PASSWORD", "")
    _warehouse = warehouse or os.getenv("SNOWFLAKE_WAREHOUSE", "")
    _database = database or os.getenv("SNOWFLAKE_DATABASE", "")
    _schema = schema or os.getenv("SNOWFLAKE_SCHEMA", "PUBLIC")
    _role = role or os.getenv("SNOWFLAKE_ROLE", "")
    _oauth_url = oauth_url or os.getenv("SNOWFLAKE_OAUTH_URL", "")
    _oauth_client_id = oauth_client_id or os.getenv("SNOWFLAKE_OAUTH_CLIENT_ID", "")
    _oauth_client_secret = oauth_client_secret or os.getenv("SNOWFLAKE_OAUTH_CLIENT_SECRET", "")
    plain_password = _password

    connect_kwargs = {
        "account": _account,
        "user": _user,
        "warehouse": _warehouse,
        "database": _database,
        "schema": _schema,
    }

    if _role:
        connect_kwargs["role"] = _role

    if _oauth_url and _oauth_client_id and _oauth_client_secret:
        token = _get_oauth_token(
            _oauth_url, _oauth_client_id, _oauth_client_secret,
            _user, plain_password, _role,
        )
        connect_kwargs["authenticator"] = "oauth"
        connect_kwargs["token"] = token
    else:
        connect_kwargs["password"] = plain_password

    return snowflake.connector.connect(**connect_kwargs)


def register(mcp):
    """Register all Snowflake tools onto the shared MCP instance."""

    @mcp.tool()
    def run_snowflake_query(
        sql: str,
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_database: str = "",
        sf_schema: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Run a SQL query on Snowflake and return results.

        Args:
            sql: SQL query to execute
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password (plaintext). Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_database: Snowflake database. Leave empty to use server default.
            sf_schema: Snowflake schema. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        _assert_read_only(sql)
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute(sql)
            columns = [col[0] for col in cursor.description] if cursor.description else []
            rows = cursor.fetchmany(500)  # cap at 500 rows
            result = {
                "columns": columns,
                "rows": [dict(zip(columns, row)) for row in rows],
                "row_count": len(rows),
            }
            return json.dumps(result, indent=2, default=str)
        finally:
            conn.close()

    @mcp.tool()
    def list_snowflake_tables(
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """List tables in a Snowflake database/schema.

        Args:
            sf_database: Database to inspect. Leave empty to use server default.
            sf_schema: Schema to inspect. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute("SHOW TABLES")
            rows = cursor.fetchall()
            tables = [
                {"name": row[1], "schema": row[3], "rows": row[5]}
                for row in rows
            ]
            if not tables:
                return "No tables found"
            return json.dumps(tables, indent=2, default=str)
        finally:
            conn.close()

    @mcp.tool()
    def describe_snowflake_table(
        table_name: str,
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Describe columns of a Snowflake table.

        Args:
            table_name: Table name to describe
            sf_database: Database. Leave empty to use server default.
            sf_schema: Schema. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute(f"DESCRIBE TABLE {table_name}")
            columns = [
                {"name": row[0], "type": row[1], "nullable": row[3]}
                for row in cursor.fetchall()
            ]
            return json.dumps(columns, indent=2)
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Navigation tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def list_snowflake_databases(
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """List all databases in the Snowflake account.

        Args:
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, "", "",
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute("SHOW DATABASES")
            rows = cursor.fetchall()
            databases = [
                {"name": row[1], "owner": row[5], "created_on": str(row[0])}
                for row in rows
            ]
            if not databases:
                return "No databases found."
            return json.dumps(databases, indent=2, default=str)
        finally:
            conn.close()

    @mcp.tool()
    def list_snowflake_schemas(
        sf_database: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """List all schemas in a Snowflake database.

        Args:
            sf_database: Database to inspect. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, "",
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            db = sf_database or os.getenv("SNOWFLAKE_DATABASE", "")
            if db:
                cursor.execute(f"SHOW SCHEMAS IN DATABASE {db}")
            else:
                cursor.execute("SHOW SCHEMAS")
            rows = cursor.fetchall()
            schemas = [
                {"name": row[1], "database": row[4], "owner": row[5]}
                for row in rows
            ]
            if not schemas:
                return "No schemas found."
            return json.dumps(schemas, indent=2, default=str)
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Table profiling tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def get_table_sample(
        table_name: str,
        num_rows: int = 10,
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Get sample rows from a Snowflake table.

        Args:
            table_name: Table name to sample from.
            num_rows: Number of rows to return (max 100, default 10).
            sf_database: Database. Leave empty to use server default.
            sf_schema: Schema. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        num_rows = min(max(num_rows, 1), 100)
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM {table_name} LIMIT {num_rows}")
            columns = [col[0] for col in cursor.description] if cursor.description else []
            rows = cursor.fetchall()
            result = {
                "columns": columns,
                "rows": [dict(zip(columns, row)) for row in rows],
                "row_count": len(rows),
            }
            return json.dumps(result, indent=2, default=str)
        finally:
            conn.close()

    @mcp.tool()
    def get_column_stats(
        table_name: str,
        column_name: str,
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Get statistics for a specific column in a Snowflake table.

        Returns count, distinct count, null count, min, max, average (numeric only),
        and up to 10 sample distinct values.

        Args:
            table_name: Table name.
            column_name: Column name to analyze.
            sf_database: Database. Leave empty to use server default.
            sf_schema: Schema. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            stats_sql = (
                f"SELECT COUNT(*), COUNT(DISTINCT {column_name}), "
                f"SUM(CASE WHEN {column_name} IS NULL THEN 1 ELSE 0 END), "
                f"MIN({column_name}), MAX({column_name}), "
                f"AVG(TRY_TO_DOUBLE({column_name}::VARCHAR)) "
                f"FROM {table_name}"
            )
            cursor.execute(stats_sql)
            row = cursor.fetchone()
            result = {
                "column": column_name,
                "total_rows": row[0],
                "distinct_count": row[1],
                "null_count": row[2],
                "min": row[3],
                "max": row[4],
                "avg": row[5],
            }
            # Fetch sample distinct values
            cursor.execute(
                f"SELECT DISTINCT {column_name} FROM {table_name} "
                f"WHERE {column_name} IS NOT NULL LIMIT 10"
            )
            result["sample_values"] = [r[0] for r in cursor.fetchall()]
            return json.dumps(result, indent=2, default=str)
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Search / discovery
    # ------------------------------------------------------------------

    @mcp.tool()
    def search_snowflake_tables(
        pattern: str,
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Search for tables matching a pattern in Snowflake.

        Args:
            pattern: Search pattern using Snowflake LIKE syntax (e.g. '%sales%').
            sf_database: Database to search in. Leave empty to use server default.
            sf_schema: Schema to search in. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute(f"SHOW TABLES LIKE '{pattern}'")
            rows = cursor.fetchall()
            tables = [
                {
                    "name": row[1],
                    "database": row[2],
                    "schema": row[3],
                    "rows": row[5],
                    "owner": row[6],
                }
                for row in rows
            ]
            if not tables:
                return f"No tables matching '{pattern}' found."
            return json.dumps(tables, indent=2, default=str)
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Query history
    # ------------------------------------------------------------------

    @mcp.tool()
    def get_query_history(
        minutes: int = 60,
        limit: int = 20,
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Get recent query history from Snowflake.

        Args:
            minutes: Lookback window in minutes (max 1440 / 24 hours, default 60).
            limit: Maximum number of queries to return (max 100, default 20).
            sf_database: Database. Leave empty to use server default.
            sf_schema: Schema. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        minutes = min(max(minutes, 1), 1440)
        limit = min(max(limit, 1), 100)
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            sql = (
                "SELECT QUERY_ID, QUERY_TEXT, EXECUTION_STATUS, START_TIME, "
                "TOTAL_ELAPSED_TIME, ROWS_PRODUCED, WAREHOUSE_NAME "
                "FROM TABLE(INFORMATION_SCHEMA.QUERY_HISTORY("
                f"RESULT_LIMIT => {limit}, "
                f"END_TIME_RANGE_START => DATEADD('MINUTE', -{minutes}, CURRENT_TIMESTAMP())"
                ")) ORDER BY START_TIME DESC"
            )
            cursor.execute(sql)
            rows = cursor.fetchall()
            queries = [
                {
                    "query_id": row[0],
                    "query_text": (row[1][:200] + "...") if row[1] and len(row[1]) > 200 else row[1],
                    "status": row[2],
                    "start_time": row[3],
                    "total_elapsed_time_ms": row[4],
                    "rows_produced": row[5],
                    "warehouse_name": row[6],
                }
                for row in rows
            ]
            if not queries:
                return f"No queries found in the last {minutes} minutes."
            return json.dumps(queries, indent=2, default=str)
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Cortex Analyst tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def list_cortex_semantic_views(
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """List available Cortex Analyst semantic views.

        Args:
            sf_database: Database containing semantic views. Falls back to SNOW_CORTEX_DATABASE env var.
            sf_schema: Schema containing semantic views. Falls back to SNOW_CORTEX_SCHEMA env var.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        _database = sf_database or os.getenv("SNOW_CORTEX_DATABASE", "")
        _schema = sf_schema or os.getenv("SNOW_CORTEX_SCHEMA", "")
        if not _database or not _schema:
            return "Database and schema are required. Set sf_database/sf_schema or SNOW_CORTEX_DATABASE/SNOW_CORTEX_SCHEMA env vars."
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, _database, _schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT NAME, COMMENT FROM {_database}.INFORMATION_SCHEMA.SEMANTIC_VIEWS "
                f"WHERE SCHEMA = '{_schema}'"
            )
            rows = cursor.fetchall()
            views = [{"name": row[0], "comment": row[1]} for row in rows]
            if not views:
                return f"No semantic views found in {_database}.{_schema}."
            return json.dumps(views, indent=2, default=str)
        finally:
            conn.close()

    @mcp.tool()
    def ask_cortex_analyst(
        question: str,
        semantic_view: str,
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Ask a natural language question to Snowflake Cortex Analyst.

        Cortex Analyst translates your question into SQL using a semantic view
        and returns the generated SQL, an answer, and follow-up suggestions.

        Args:
            question: Natural language question to ask.
            semantic_view: Name of the semantic view to query against.
            sf_database: Database containing the semantic view. Falls back to SNOW_CORTEX_DATABASE env var.
            sf_schema: Schema containing the semantic view. Falls back to SNOW_CORTEX_SCHEMA env var.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password (plaintext). Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        import requests as req

        _account = sf_account or os.getenv("SNOWFLAKE_ACCOUNT", "")
        _user = sf_user or os.getenv("SNOWFLAKE_USER", "")
        _password = sf_password or os.getenv("SNOWFLAKE_PASSWORD", "")
        _database = sf_database or os.getenv("SNOW_CORTEX_DATABASE", "")
        _schema = sf_schema or os.getenv("SNOW_CORTEX_SCHEMA", "")
        _role = sf_role or os.getenv("SNOWFLAKE_ROLE", "")
        _oauth_url = sf_oauth_url or os.getenv("SNOWFLAKE_OAUTH_URL", "")
        _oauth_client_id = sf_oauth_client_id or os.getenv("SNOWFLAKE_OAUTH_CLIENT_ID", "")
        _oauth_client_secret = sf_oauth_client_secret or os.getenv("SNOWFLAKE_OAUTH_CLIENT_SECRET", "")

        if not _account:
            return "Snowflake account is required."
        if not _database or not _schema:
            return "Database and schema are required for Cortex Analyst."

        # Get auth token — OAuth if available, otherwise use keypair/password via connector
        if _oauth_url and _oauth_client_id and _oauth_client_secret:
            token = _get_oauth_token(
                _oauth_url, _oauth_client_id, _oauth_client_secret,
                _user, _password, _role,
            )
        else:
            # Fall back to getting a session token via snowflake.connector
            conn = _get_snowflake_connection(
                _account, _user, _password, "", _database, _schema,
                _role, _oauth_url, _oauth_client_id, _oauth_client_secret,
            )
            try:
                token = conn.rest.token
            finally:
                conn.close()

        url = f"https://{_account}.snowflakecomputing.com/api/v2/cortex/analyst/message"
        headers = {
            "Authorization": f"Snowflake Token=\"{token}\"",
            "Content-Type": "application/json",
        }
        payload = {
            "messages": [{"role": "user", "content": [{"type": "text", "text": question}]}],
            "semantic_model": f"@{_database}.{_schema}.{semantic_view}",
        }

        resp = req.post(url, headers=headers, json=payload)
        if not resp.ok:
            return f"Cortex Analyst error {resp.status_code}: {resp.text[:500]}"

        data = resp.json()
        message_content = data.get("message", {}).get("content", [])

        sql_statement = None
        answer_text = None
        suggestions = []
        for item in message_content:
            if item.get("type") == "sql":
                sql_statement = item.get("statement")
            elif item.get("type") == "text":
                answer_text = item.get("text")
            elif item.get("type") == "suggestions":
                suggestions = item.get("suggestions", [])

        result = {
            "semantic_view": semantic_view,
            "sql": sql_statement,
            "answer": answer_text,
            "suggestions": suggestions or data.get("suggestions", []),
        }
        return json.dumps(result, indent=2, default=str)

    # ------------------------------------------------------------------
    # Cortex LLM function tools
    # ------------------------------------------------------------------

    @mcp.tool()
    def cortex_complete(
        prompt: str,
        model: str = "mistral-large2",
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Run Snowflake Cortex COMPLETE — generate text using an LLM hosted on Snowflake.

        Available models: mistral-large2, llama3.1-70b, llama3.1-8b, snowflake-arctic, and more.

        Args:
            prompt: The text prompt to send to the model.
            model: Model name (default: mistral-large2).
            sf_database: Database. Leave empty to use server default.
            sf_schema: Schema. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            # Escape single quotes in prompt and model
            safe_prompt = prompt.replace("'", "\\'")
            safe_model = model.replace("'", "\\'")
            cursor.execute(
                f"SELECT SNOWFLAKE.CORTEX.COMPLETE('{safe_model}', '{safe_prompt}')"
            )
            row = cursor.fetchone()
            result = {"model": model, "response": row[0] if row else None}
            return json.dumps(result, indent=2, default=str)
        finally:
            conn.close()

    @mcp.tool()
    def cortex_analyze_text(
        text: str,
        function: str,
        target_language: str = "en",
        sf_database: str = "",
        sf_schema: str = "",
        sf_account: str = "",
        sf_user: str = "",
        sf_password: str = "",
        sf_warehouse: str = "",
        sf_role: str = "",
        sf_oauth_url: str = "",
        sf_oauth_client_id: str = "",
        sf_oauth_client_secret: str = "",
    ) -> str:
        """Analyze text using Snowflake Cortex AI functions (SUMMARIZE, SENTIMENT, or TRANSLATE).

        Args:
            text: The text to analyze.
            function: One of: 'summarize', 'sentiment', 'translate'.
            target_language: Target language code for translation (default: 'en'). Only used with 'translate'.
            sf_database: Database. Leave empty to use server default.
            sf_schema: Schema. Leave empty to use server default.
            sf_account: Snowflake account identifier. Leave empty to use server default.
            sf_user: Snowflake username. Leave empty to use server default.
            sf_password: Snowflake password. Leave empty to use server default.
            sf_warehouse: Snowflake warehouse. Leave empty to use server default.
            sf_role: Snowflake role. Leave empty to use server default.
            sf_oauth_url: OAuth token URL. Leave empty to use server default.
            sf_oauth_client_id: OAuth client ID. Leave empty to use server default.
            sf_oauth_client_secret: OAuth client secret. Leave empty to use server default.
        """
        fn = function.lower().strip()
        if fn not in ("summarize", "sentiment", "translate"):
            return f"Unknown function '{function}'. Use one of: summarize, sentiment, translate."

        conn = _get_snowflake_connection(
            sf_account, sf_user, sf_password, sf_warehouse, sf_database, sf_schema,
            sf_role, sf_oauth_url, sf_oauth_client_id, sf_oauth_client_secret,
        )
        try:
            cursor = conn.cursor()
            safe_text = text.replace("'", "\\'")
            if fn == "summarize":
                sql = f"SELECT SNOWFLAKE.CORTEX.SUMMARIZE('{safe_text}')"
            elif fn == "sentiment":
                sql = f"SELECT SNOWFLAKE.CORTEX.SENTIMENT('{safe_text}')"
            else:
                safe_lang = target_language.replace("'", "\\'")
                sql = f"SELECT SNOWFLAKE.CORTEX.TRANSLATE('{safe_text}', '', '{safe_lang}')"

            cursor.execute(sql)
            row = cursor.fetchone()
            result = {"function": fn, "result": row[0] if row else None}
            return json.dumps(result, indent=2, default=str)
        finally:
            conn.close()
