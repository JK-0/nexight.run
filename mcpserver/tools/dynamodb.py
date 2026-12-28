"""
Amazon DynamoDB tools — PartiQL (read-only) + table introspection.

Connection: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION env vars by
default (or an IAM role when running on AWS). Callers (or the agent, via per-topic
credentials) may pass explicit values to target a different account/region.

Dependencies: pip install boto3
"""

import os

import boto3
from boto3.dynamodb.types import TypeDeserializer

from mcpserver.tools._common import assert_read_only, dump

_deserializer = TypeDeserializer()


def _get_client(region="", aws_access_key_id="", aws_secret_access_key=""):
    """Build a DynamoDB client; falls back to env vars / IAM role for empty args."""
    session = boto3.Session(
        aws_access_key_id=aws_access_key_id or os.getenv("AWS_ACCESS_KEY_ID") or None,
        aws_secret_access_key=aws_secret_access_key or os.getenv("AWS_SECRET_ACCESS_KEY") or None,
        region_name=region or os.getenv("AWS_REGION") or None,
    )
    return session.client("dynamodb")


def _decode(item: dict) -> dict:
    """Convert a DynamoDB attribute-value item to plain Python."""
    return {k: _deserializer.deserialize(v) for k, v in item.items()}


def register(mcp):
    """Register DynamoDB tools onto the shared MCP instance."""

    @mcp.tool()
    def list_dynamodb_tables(region="", aws_access_key_id="", aws_secret_access_key="") -> str:
        """List DynamoDB table names in the region.

        Args:
            region: AWS region. Leave empty to use server default.
            aws_access_key_id: AWS access key. Leave empty to use server default.
            aws_secret_access_key: AWS secret key. Leave empty to use server default.
        """
        client = _get_client(region, aws_access_key_id, aws_secret_access_key)
        return dump(client.list_tables().get("TableNames", []))

    @mcp.tool()
    def describe_dynamodb_table(table_name: str, region="", aws_access_key_id="", aws_secret_access_key="") -> str:
        """Describe a table's key schema, attribute definitions, and item count.

        Args:
            table_name: Table to describe.
            region: AWS region. Leave empty to use server default.
            aws_access_key_id: AWS access key. Leave empty to use server default.
            aws_secret_access_key: AWS secret key. Leave empty to use server default.
        """
        client = _get_client(region, aws_access_key_id, aws_secret_access_key)
        t = client.describe_table(TableName=table_name)["Table"]
        return dump({
            "table": table_name,
            "item_count": t.get("ItemCount"),
            "key_schema": t.get("KeySchema"),
            "attribute_definitions": t.get("AttributeDefinitions"),
        })

    @mcp.tool()
    def run_partiql_query(statement: str, region="", aws_access_key_id="", aws_secret_access_key="") -> str:
        """Run a read-only PartiQL SELECT on DynamoDB; returns up to 100 items.

        Quote the table name, e.g. SELECT * FROM "Orders" WHERE status = 'paid'.
        PartiQL has no joins. Args:
            statement: A PartiQL SELECT statement.
            region: AWS region. Leave empty to use server default.
            aws_access_key_id: AWS access key. Leave empty to use server default.
            aws_secret_access_key: AWS secret key. Leave empty to use server default.
        """
        assert_read_only(statement, allowed=("SELECT",))
        client = _get_client(region, aws_access_key_id, aws_secret_access_key)
        resp = client.execute_statement(Statement=statement, Limit=100)
        items = [_decode(i) for i in resp.get("Items", [])]
        return dump({"items": items, "count": len(items)})

    @mcp.tool()
    def scan_dynamodb_table(table_name: str, limit: int = 25, region="", aws_access_key_id="", aws_secret_access_key="") -> str:
        """Scan up to limit (max 100) items from a table — useful to infer attributes. Costly on large tables.

        Args:
            table_name: Table to scan.
            limit: Items to return (max 100, default 25).
            region: AWS region. Leave empty to use server default.
            aws_access_key_id: AWS access key. Leave empty to use server default.
            aws_secret_access_key: AWS secret key. Leave empty to use server default.
        """
        limit = min(max(int(limit), 1), 100)
        client = _get_client(region, aws_access_key_id, aws_secret_access_key)
        resp = client.scan(TableName=table_name, Limit=limit)
        items = [_decode(i) for i in resp.get("Items", [])]
        return dump({"items": items, "count": len(items)})
