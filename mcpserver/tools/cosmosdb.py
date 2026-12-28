"""
Azure Cosmos DB tools — Core (NoSQL) SQL API, read-only.

Connection: COSMOS_ENDPOINT / COSMOS_KEY / COSMOS_DATABASE env vars by default.
Callers (or the agent, via per-topic credentials) may pass explicit values to
target a different account/database.

Cosmos SQL queries run against a single container aliased `c`, e.g.
    SELECT * FROM c WHERE c.status = "active"
There are no cross-container joins.

Dependencies: pip install azure-cosmos
"""

import os

from mcpserver.tools._common import assert_read_only, dump


def _get_db(endpoint="", key="", database=""):
    """Return a Cosmos database client; falls back to env vars for empty args."""
    from azure.cosmos import CosmosClient

    client = CosmosClient(
        endpoint or os.getenv("COSMOS_ENDPOINT", ""),
        credential=key or os.getenv("COSMOS_KEY", ""),
    )
    return client.get_database_client(database or os.getenv("COSMOS_DATABASE", ""))


def register(mcp):
    """Register Cosmos DB tools onto the shared MCP instance."""

    @mcp.tool()
    def list_cosmos_containers(database="", endpoint="", key="") -> str:
        """List container IDs in the Cosmos database.

        Args:
            database: Database name. Leave empty to use server default.
            endpoint: Account endpoint URL. Leave empty to use server default.
            key: Account key. Leave empty to use server default.
        """
        db = _get_db(endpoint, key, database)
        return dump([c["id"] for c in db.list_containers()])

    @mcp.tool()
    def query_cosmos_container(container: str, query: str, database="", endpoint="", key="") -> str:
        """Run a read-only Cosmos Core SQL query against a container; returns up to 100 items.

        Args:
            container: Container ID to query (aliased `c` in the query).
            query: Cosmos SQL, e.g. 'SELECT * FROM c WHERE c.type = "order"'.
            database: Database name. Leave empty to use server default.
            endpoint: Account endpoint URL. Leave empty to use server default.
            key: Account key. Leave empty to use server default.
        """
        assert_read_only(query)
        cont = _get_db(endpoint, key, database).get_container_client(container)
        items = list(cont.query_items(query=query, max_item_count=100, enable_cross_partition_query=True))[:100]
        return dump({"items": items, "count": len(items)})

    @mcp.tool()
    def get_cosmos_sample(container: str, num_items: int = 10, database="", endpoint="", key="") -> str:
        """Return up to num_items (max 100) sample documents from a container — also useful to infer its fields.

        Args:
            container: Container ID to sample.
            num_items: Items to return (max 100, default 10).
            database: Database name. Leave empty to use server default.
            endpoint: Account endpoint URL. Leave empty to use server default.
            key: Account key. Leave empty to use server default.
        """
        num_items = min(max(int(num_items), 1), 100)
        cont = _get_db(endpoint, key, database).get_container_client(container)
        items = list(cont.query_items(query=f"SELECT TOP {num_items} * FROM c", enable_cross_partition_query=True))
        return dump({"items": items, "count": len(items)})
