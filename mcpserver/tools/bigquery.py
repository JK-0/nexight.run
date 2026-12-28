"""
Google BigQuery tools — Standard SQL, read-only.

Connection: BIGQUERY_PROJECT plus credentials via BIGQUERY_SERVICE_ACCOUNT_JSON
(inline JSON string — service account or authorized_user) or
GOOGLE_APPLICATION_CREDENTIALS (key file path) env vars by default.
Callers (or the agent, via per-topic credentials) may pass an explicit
project / service_account_json to target a different project.

Dependencies: pip install google-cloud-bigquery
"""

import json
import os

from mcpserver.tools._common import assert_read_only, dump

_BQ_SCOPES = ["https://www.googleapis.com/auth/bigquery.readonly"]


def _get_client(project="", service_account_json=""):
    """Build a BigQuery client; falls back to env vars / ADC when args are empty."""

    from google.cloud import bigquery

    sa = service_account_json or os.getenv("BIGQUERY_SERVICE_ACCOUNT_JSON", "")
    proj = project or os.getenv("BIGQUERY_PROJECT", "") or None
    if sa:
        info = json.loads(sa) if isinstance(sa, str) else sa
        cred_type = info.get("type", "")
        if cred_type == "authorized_user":
            from google.oauth2.credentials import Credentials

            creds = Credentials.from_authorized_user_info(info)
            return bigquery.Client(project=proj or info.get("quota_project_id"), credentials=creds)
        else:
            from google.oauth2 import service_account

            creds = service_account.Credentials.from_service_account_info(info, scopes=_BQ_SCOPES)
            return bigquery.Client(project=proj or info.get("project_id"), credentials=creds)
    return bigquery.Client(project=proj)


def register(mcp):
    """Register BigQuery tools onto the shared MCP instance."""

    @mcp.tool()
    def run_bigquery_query(sql: str, project="", service_account_json="") -> str:
        """Run a read-only BigQuery Standard SQL query; returns up to 500 rows as JSON.

        Use fully-qualified `project.dataset.table` names. Args:
            sql: A read-only Standard SQL query (SELECT/WITH).
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        assert_read_only(sql)
        client = _get_client(project, service_account_json)
        rows = [dict(r) for r in client.query(sql).result(max_results=500)]
        return dump({
            "columns": list(rows[0].keys()) if rows else [],
            "rows": rows,
            "row_count": len(rows),
        })

    @mcp.tool()
    def list_bigquery_datasets(project="", service_account_json="") -> str:
        """List dataset IDs in the project.

        Args:
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        client = _get_client(project, service_account_json)
        return dump([d.dataset_id for d in client.list_datasets()])

    @mcp.tool()
    def list_bigquery_tables(dataset: str, project="", service_account_json="") -> str:
        """List table IDs in a dataset.

        Args:
            dataset: Dataset ID to list.
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        client = _get_client(project, service_account_json)
        return dump([t.table_id for t in client.list_tables(dataset)])

    @mcp.tool()
    def describe_bigquery_table(dataset: str, table: str, project="", service_account_json="") -> str:
        """Describe a table's schema (column name, type, mode) and row count.

        Args:
            dataset: Dataset ID containing the table.
            table: Table ID to describe.
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
        """
        client = _get_client(project, service_account_json)
        ref = f"{client.project}.{dataset}.{table}"
        t = client.get_table(ref)
        cols = [{"name": f.name, "type": f.field_type, "mode": f.mode} for f in t.schema]
        return dump({"table": ref, "num_rows": t.num_rows, "columns": cols})
