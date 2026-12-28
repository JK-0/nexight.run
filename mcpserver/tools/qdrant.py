"""
Qdrant vector-store (RAG) tools — semantic search over indexed documents.

Reuses the app's vector-store config (apps.agents.vector_store) so the query
embedding model and Qdrant client exactly match document ingestion. Each RAG
topic is a collection named topic_<id>; each point's payload carries the chunk
text, source filename, and chunk index.

Connection: QDRANT_URL / QDRANT_API_KEY / LLM_API_KEY / EMBEDDING_MODEL (read via
Django settings). The MCP server runs inside Django context, so these resolve the
same way they do for the web app.

Dependencies: qdrant-client, langchain-openai (already required by the app).
"""

from mcpserver.tools._common import dump


def _qdrant_client(url="", api_key=""):
    """Build a Qdrant client from per-topic credentials, falling back to the
    server's vector-store config (QDRANT_URL / QDRANT_API_KEY) when empty."""
    if url:
        from qdrant_client import QdrantClient

        kwargs = {"url": url, "timeout": 30}
        if api_key:
            kwargs["api_key"] = api_key
        return QdrantClient(**kwargs)
    from apps.agents.vector_store import get_qdrant_client

    return get_qdrant_client()


def register(mcp):
    """Register Qdrant RAG tools onto the shared MCP instance."""

    @mcp.tool()
    def list_qdrant_collections(url="", api_key="") -> str:
        """List vector-store collections (one per RAG topic, named topic_<id>)."""
        client = _qdrant_client(url, api_key)
        return dump([{"name": c.name} for c in client.get_collections().collections])

    @mcp.tool()
    def get_qdrant_collection_info(collection_name: str, url="", api_key="") -> str:
        """Get a collection's point count, vector size, and status.

        Args:
            collection_name: Collection to inspect (e.g. 'topic_3').
        """
        info = _qdrant_client(url, api_key).get_collection(collection_name)
        vectors_cfg = info.config.params.vectors
        return dump({
            "points_count": info.points_count,
            "status": str(info.status),
            "vector_size": getattr(vectors_cfg, "size", None),
        })

    @mcp.tool()
    def search_qdrant(collection_name: str, query: str, top_k: int = 5, url="", api_key="") -> str:
        """Semantic search a collection; returns the top_k most relevant chunks with source and score.

        Args:
            collection_name: Collection to search (e.g. 'topic_3').
            query: Natural-language search text.
            top_k: Number of chunks to return (max 20, default 5).
        """
        top_k = min(max(int(top_k), 1), 20)
        from apps.agents.vector_store import get_embeddings

        client = _qdrant_client(url, api_key)
        vector = get_embeddings().embed_query(query)
        results = client.query_points(
            collection_name=collection_name, query=vector, limit=top_k, with_payload=True
        )
        hits = [
            {
                "text": p.payload.get("text", ""),
                "filename": p.payload.get("filename", "unknown"),
                "chunk_index": p.payload.get("chunk_index", 0),
                "score": round(p.score, 4),
            }
            for p in results.points
        ]
        return dump({"hits": hits, "count": len(hits)})
