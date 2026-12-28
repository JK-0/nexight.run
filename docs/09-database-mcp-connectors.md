# 09 — Database MCP Connectors

Nine databases plus the vector store are exposed as **MCP apps** (one endpoint
each under `/mcp/<app>`), so the chat agent — and any external MCP client — can
ask natural-language questions and have the LLM discover schema, write a
read-only query, run it, and summarize the result.

| App | Database | Query surface | SDK |
| --- | -------- | ------------- | --- |
| `azuresql`   | Azure SQL Database (SQL Server) | T-SQL `SELECT` | `pymssql` |
| `bigquery`   | Google BigQuery | Standard SQL `SELECT` | `google-cloud-bigquery` |
| `postgres`   | PostgreSQL (incl. Neon) | SQL `SELECT` | SQLAlchemy + `psycopg2` |
| `mysql`      | MySQL | SQL `SELECT` | SQLAlchemy + `pymysql` |
| `cosmosdb`   | Azure Cosmos DB (Core/NoSQL API) | Cosmos SQL (`SELECT … FROM c`) | `azure-cosmos` |
| `dynamodb`   | Amazon DynamoDB | PartiQL `SELECT` + scan | `boto3` |
| `firestore`  | Google Cloud Firestore | structured filters | `google-cloud-firestore` |
| `realtimedb` | Firebase Realtime Database | path + orderBy/equalTo | `google-auth` + REST |
| `qdrant`     | Qdrant vector store (RAG) | semantic search | `qdrant-client` + `langchain-openai` |

`postgres` and `mysql` share one SQLAlchemy tool builder
([`_sql.py`](../mcpserver/tools/_sql.py)). `qdrant` reuses the app's own
vector-store config ([`vector_store.py`](../apps/agents/vector_store.py)) so its
query embeddings match document ingestion exactly.

These join the existing apps (`snowflake`, `jira`, `cloudwatch`, `tableau`).
The enabled set is defined in two places that must stay in sync:
[`runmcp.py`](../apps/db/management/commands/runmcp.py) `--apps` default and the
[`server.py`](../mcpserver/server.py) `MCP_APPS` fallback.

## How a query flows

```
chat (kind=mcp topic) → MCPAgent → MCP server /mcp/<app>/mcp → tool → cloud DB
```

[`MCPAgent`](../apps/agents/mcp_agent.py) loads each enabled app's tools, then
runs a ReAct loop: the LLM lists/describes/samples to learn the structure, then
issues a read-only query. **Credentials are injected into each tool call
server-side from the topic config — they never pass through the LLM prompt**, so
large secrets (GCP service-account JSON) stay out of context.

## Each tool's tools

- **azuresql:** `run_azuresql_query`, `list_azuresql_tables`, `describe_azuresql_table`, `get_azuresql_sample`
- **bigquery:** `run_bigquery_query`, `list_bigquery_datasets`, `list_bigquery_tables`, `describe_bigquery_table`
- **postgres:** `run_postgres_query`, `list_postgres_tables`, `describe_postgres_table`, `get_postgres_sample`
- **mysql:** `run_mysql_query`, `list_mysql_tables`, `describe_mysql_table`, `get_mysql_sample`
- **cosmosdb:** `list_cosmos_containers`, `query_cosmos_container`, `get_cosmos_sample`
- **dynamodb:** `list_dynamodb_tables`, `describe_dynamodb_table`, `run_partiql_query`, `scan_dynamodb_table`
- **firestore:** `list_firestore_collections`, `sample_firestore_documents`, `query_firestore_collection`, `get_firestore_document`
- **realtimedb:** `list_rtdb_keys`, `get_rtdb_path`, `query_rtdb`
- **qdrant:** `list_qdrant_collections`, `get_qdrant_collection_info`, `search_qdrant`

Every query tool is **read-only** (guarded by `assert_read_only` in
[`_common.py`](../mcpserver/tools/_common.py); NoSQL tools only call read APIs)
and **row-capped** (≤100 rows/items). The real safety boundary is connecting
with **least-privilege, read-only credentials** per database.

## Credentials — two ways

Every tool takes its credentials as explicit arguments **and** falls back to
server env vars when those are empty (same pattern as `snowflake`/`cloudwatch`).

**1) Server defaults (single-tenant)** — set on the `nexight-mcp` container
(ACA secrets / env). The MCP server uses them when the agent passes nothing:

| App | Env vars |
| --- | -------- |
| azuresql | `AZURE_SQL_HOST`, `AZURE_SQL_PORT`, `AZURE_SQL_DATABASE`, `AZURE_SQL_USER`, `AZURE_SQL_PASSWORD` |
| bigquery | `BIGQUERY_PROJECT`, `BIGQUERY_SERVICE_ACCOUNT_JSON` (or `GOOGLE_APPLICATION_CREDENTIALS`) |
| postgres | `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DATABASE`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_SSLMODE` |
| mysql | `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD` |
| cosmosdb | `COSMOS_ENDPOINT`, `COSMOS_KEY`, `COSMOS_DATABASE` |
| dynamodb | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` |
| firestore | `FIRESTORE_PROJECT`, `FIRESTORE_SERVICE_ACCOUNT_JSON` |
| realtimedb | `REALTIMEDB_URL`, `REALTIMEDB_SERVICE_ACCOUNT_JSON` |
| qdrant | `QDRANT_URL`, `QDRANT_API_KEY`, `LLM_API_KEY`, `EMBEDDING_MODEL` (already set on the MCP container) |

**2) Per-topic (multi-tenant)** — store credentials in the topic's
`context_metadata.mcp_config` (Django admin). The agent injects them per call.
Keys must match the tool argument names:

```json
{
  "mcp_server_url": "https://mcp.nexight.run",
  "enabled_apps": ["bigquery", "dynamodb"],
  "credentials": {
    "bigquery": {"project": "my-proj", "service_account_json": "{...}"},
    "dynamodb": {"region": "us-east-1",
                 "aws_access_key_id": "AKIA...",
                 "aws_secret_access_key": "..."}
  }
}
```

To use these in chat: create a Topic with `kind = mcp`, set its `mcp_config` as
above, then chat against it. The internal agent key's `scopes` are refreshed to
all enabled apps automatically on `runmcp` startup.

## Deploy notes

- Dependencies are pinned in [`pyproject.toml`](../pyproject.toml); `pymssql`
  ships self-contained wheels, so **no ODBC system packages** are needed in the
  image. `uv.lock` is regenerated — the `--frozen` build will pick them up.
- No new infra: the tools run inside the existing `nexight-mcp` Container App.
- DynamoDB reuses the `boto3` already present for `cloudwatch`; `postgres`,
  `mysql`, and `qdrant` add **no** dependencies (SQLAlchemy, psycopg2, pymysql,
  qdrant-client, and langchain-openai are already required).
