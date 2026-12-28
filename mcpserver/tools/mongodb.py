"""
MongoDB tools — read-only queries via pymongo.

Supports Azure Cosmos DB for MongoDB vCore and standard MongoDB clusters.
Connection: MONGODB_URI env var by default, or explicit connection_uri per call.

Dependencies: pip install pymongo[srv]
"""

import os

from mcpserver.tools._common import dump


def _get_client(connection_uri=""):
    """Return a MongoClient; falls back to MONGODB_URI env var."""

    from pymongo import MongoClient

    uri = connection_uri or os.getenv("MONGODB_URI", "")
    if not uri:
        raise ValueError("No MongoDB connection URI provided.")
    return MongoClient(uri)


def register(mcp):
    """Register MongoDB tools onto the shared MCP instance."""

    @mcp.tool()
    def list_mongodb_databases(connection_uri="") -> str:
        """List all database names in the MongoDB cluster.

        Args:
            connection_uri: MongoDB connection string. Leave empty to use server default.
        """

        client = _get_client(connection_uri)
        return dump(client.list_database_names())

    @mcp.tool()
    def list_mongodb_collections(database: str, connection_uri="") -> str:
        """List all collection names in a MongoDB database.

        Args:
            database: Database name.
            connection_uri: MongoDB connection string. Leave empty to use server default.
        """

        client = _get_client(connection_uri)
        return dump(client[database].list_collection_names())

    @mcp.tool()
    def find_mongodb_documents(
        database: str,
        collection: str,
        filter: str = "{}",
        projection: str = "",
        limit: int = 20,
        connection_uri: str = "",
    ) -> str:
        """Run a read-only find query on a MongoDB collection; returns up to 100 documents.

        Args:
            database: Database name.
            collection: Collection name.
            filter: JSON filter document, e.g. '{"status": "active"}'. Default: '{}' (all).
            projection: JSON projection, e.g. '{"name": 1, "email": 1}'. Leave empty for all fields.
            limit: Max documents to return (max 100, default 20).
            connection_uri: MongoDB connection string. Leave empty to use server default.
        """

        import json

        client = _get_client(connection_uri)
        coll = client[database][collection]
        limit = min(max(int(limit), 1), 100)
        filt = json.loads(filter) if filter else {}
        proj = json.loads(projection) if projection else None
        docs = list(coll.find(filt, proj).limit(limit))
        for doc in docs:
            if "_id" in doc:
                doc["_id"] = str(doc["_id"])
        return dump({"documents": docs, "count": len(docs)})

    @mcp.tool()
    def get_mongodb_sample(
        database: str,
        collection: str,
        num_items: int = 5,
        connection_uri: str = "",
    ) -> str:
        """Return sample documents from a collection — useful to discover its schema/fields.

        Args:
            database: Database name.
            collection: Collection name.
            num_items: Number of sample documents (max 100, default 5).
            connection_uri: MongoDB connection string. Leave empty to use server default.
        """

        client = _get_client(connection_uri)
        coll = client[database][collection]
        num_items = min(max(int(num_items), 1), 100)
        docs = list(coll.find().limit(num_items))
        for doc in docs:
            if "_id" in doc:
                doc["_id"] = str(doc["_id"])
        return dump({"documents": docs, "count": len(docs)})

    @mcp.tool()
    def aggregate_mongodb(
        database: str,
        collection: str,
        pipeline: str,
        connection_uri: str = "",
    ) -> str:
        """Run a read-only aggregation pipeline on a MongoDB collection; returns up to 100 results.

        Args:
            database: Database name.
            collection: Collection name.
            pipeline: JSON array of aggregation stages, e.g. '[{"$match": {"status": "active"}}, {"$group": {"_id": "$category", "count": {"$sum": 1}}}]'.
            connection_uri: MongoDB connection string. Leave empty to use server default.
        """

        import json

        BLOCKED_STAGES = {"$out", "$merge"}
        client = _get_client(connection_uri)
        coll = client[database][collection]
        stages = json.loads(pipeline)
        for stage in stages:
            for key in stage:
                if key.lower() in BLOCKED_STAGES:
                    raise ValueError(f"Write stage '{key}' is not allowed. Read-only queries only.")
        stages.append({"$limit": 100})
        docs = list(coll.aggregate(stages))
        for doc in docs:
            if "_id" in doc:
                doc["_id"] = str(doc["_id"])
        return dump({"results": docs, "count": len(docs)})
