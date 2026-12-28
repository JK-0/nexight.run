"""
Single source of truth for connector types.

Every Connection has a `connection_type` that is also the MCP app name
(postgres, bigquery, dynamodb, …). CONNECTION_SPEC drives:
  - Connection model choices (apps.db.models.Connection.CONNECTION_TYPES)
  - the dynamic connection form (apps.web.forms.ConnectionForm)
  - mapping a connection's stored config to each MCP tool's credential argument
    names (topic_credentials), injected per call by apps.agents.mcp_agent.

Each field's `name` is both the form field / config key AND the MCP tool argument
name, unless `tool_arg` overrides it (Snowflake, Jira, Tableau use prefixed args).

Workflow: docs/09-database-mcp-connectors.md → "Credentials"
"""
from collections import OrderedDict

TEXT, PASSWORD, NUMBER, TEXTAREA = "text", "password", "number", "textarea"


def _f(name, label, kind=TEXT, required=True, placeholder="", tool_arg=None):
    return {
        "name": name, "label": label, "kind": kind, "required": required,
        "placeholder": placeholder, "tool_arg": tool_arg or name,
    }


CONNECTION_SPEC = OrderedDict([
    ("postgres", {"label": "PostgreSQL", "sql": True, "default_port": 5432, "fields": [
        _f("host", "Host", placeholder="db.example.com"),
        _f("port", "Port", NUMBER, required=False, placeholder="5432"),
        _f("database", "Database", placeholder="analytics"),
        _f("user", "User", placeholder="readonly_user"),
        _f("password", "Password", PASSWORD),
        _f("sslmode", "SSL mode", required=False, placeholder="require"),
    ]}),
    ("mysql", {"label": "MySQL", "sql": True, "default_port": 3306, "fields": [
        _f("host", "Host", placeholder="db.example.com"),
        _f("port", "Port", NUMBER, required=False, placeholder="3306"),
        _f("database", "Database"),
        _f("user", "User"),
        _f("password", "Password", PASSWORD),
    ]}),
    ("snowflake", {"label": "Snowflake", "sql": True, "fields": [
        _f("account", "Account", placeholder="org-account", tool_arg="sf_account"),
        _f("user", "User", tool_arg="sf_user"),
        _f("password", "Password", PASSWORD, tool_arg="sf_password"),
        _f("warehouse", "Warehouse", required=False, placeholder="COMPUTE_WH", tool_arg="sf_warehouse"),
        _f("database", "Database", tool_arg="sf_database"),
        _f("schema", "Schema", required=False, placeholder="PUBLIC", tool_arg="sf_schema"),
    ]}),
    ("azuresql", {"label": "Azure SQL", "sql": False, "fields": [
        _f("host", "Host", placeholder="server.database.windows.net"),
        _f("port", "Port", NUMBER, required=False, placeholder="1433"),
        _f("database", "Database"),
        _f("user", "User"),
        _f("password", "Password", PASSWORD),
    ]}),
    ("bigquery", {"label": "BigQuery", "sql": False, "fields": [
        _f("project", "GCP project", placeholder="my-project"),
        _f("service_account_json", "Service account JSON", TEXTAREA, placeholder='{ "type": "service_account", ... }'),
    ]}),
    ("cosmosdb", {"label": "Cosmos DB", "sql": False, "fields": [
        _f("endpoint", "Endpoint", placeholder="https://acct.documents.azure.com:443/"),
        _f("key", "Key", PASSWORD),
        _f("database", "Database"),
    ]}),
    ("mongodb", {"label": "MongoDB", "sql": False, "fields": [
        _f("connection_uri", "Connection URI", PASSWORD, placeholder="mongodb+srv://user:pass@host/?tls=true"),
    ]}),
    ("dynamodb", {"label": "DynamoDB", "sql": False, "fields": [
        _f("region", "Region", placeholder="us-east-1"),
        _f("aws_access_key_id", "Access key ID"),
        _f("aws_secret_access_key", "Secret access key", PASSWORD),
    ]}),
    ("firestore", {"label": "Firestore", "sql": False, "fields": [
        _f("project", "GCP project", placeholder="my-project"),
        _f("service_account_json", "Service account JSON", TEXTAREA, placeholder='{ "type": "service_account", ... }'),
        _f("database", "Database ID", required=False, placeholder="(default)"),
    ]}),
    ("realtimedb", {"label": "Firebase Realtime DB", "sql": False, "fields": [
        _f("database_url", "Database URL", placeholder="https://app.firebaseio.com"),
        _f("service_account_json", "Service account JSON", TEXTAREA, placeholder='{ "type": "service_account", ... }'),
    ]}),
    ("qdrant", {"label": "Qdrant", "sql": False, "fields": [
        _f("url", "URL", placeholder="https://xyz.qdrant.io"),
        _f("api_key", "API key", PASSWORD, required=False),
    ]}),
    ("jira", {"label": "Jira", "sql": False, "fields": [
        _f("server_url", "Server URL", placeholder="https://you.atlassian.net", tool_arg="jira_server_url"),
        _f("email", "Email", required=False, placeholder="you@example.com (Cloud only)", tool_arg="jira_email"),
        _f("api_token", "API token / PAT", PASSWORD, tool_arg="jira_api_token"),
    ]}),
    ("cloudwatch", {"label": "CloudWatch", "sql": False, "fields": [
        _f("aws_access_key_id", "Access key ID"),
        _f("aws_secret_access_key", "Secret access key", PASSWORD),
        _f("aws_region", "Region", placeholder="us-east-1"),
    ]}),
    ("tableau", {"label": "Tableau", "sql": False, "fields": [
        _f("server_url", "Server URL", placeholder="https://tableau.example.com", tool_arg="tb_server_url"),
        _f("site", "Site", required=False, placeholder="(default site)", tool_arg="tb_site"),
        _f("token_name", "PAT name", tool_arg="tb_token_name"),
        _f("token_secret", "PAT secret", PASSWORD, tool_arg="tb_token_secret"),
    ]}),
])

CONNECTION_TYPE_CHOICES = [(key, info["label"]) for key, info in CONNECTION_SPEC.items()]
# Types queryable directly via SQLAlchemy (apps.agents.db_connector) — eligible
# to back a structured (SQL) topic. Others are MCP-only.
SQL_TYPES = [key for key, info in CONNECTION_SPEC.items() if info["sql"]]


def type_label(connection_type):
    spec = CONNECTION_SPEC.get(connection_type)
    return spec["label"] if spec else connection_type


def topic_credentials(connection):
    """Map a connection's stored config to that app's MCP tool argument names.

    Only non-empty, spec-declared fields are returned, so we never pass an
    unexpected kwarg into a tool call (which langchain-mcp would reject)."""
    spec = CONNECTION_SPEC.get(connection.connection_type)
    if not spec:
        return {}
    config = connection.config or {}
    creds = {}
    for field in spec["fields"]:
        value = config.get(field["name"])
        if value not in (None, ""):
            creds[field["tool_arg"]] = value
    return creds
