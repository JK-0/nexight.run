# Workflow: docs/06-chat-workflow.md → "Agent Architecture > Vector Store"
from django.conf import settings
from django.utils import timezone

from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct,
    Filter, FieldCondition, MatchValue, FilterSelector,
)

import uuid


def get_qdrant_client():
    kwargs = {'url': settings.QDRANT_URL, 'timeout': 30}
    if settings.QDRANT_API_KEY:
        kwargs['api_key'] = settings.QDRANT_API_KEY
    return QdrantClient(**kwargs)


def get_embeddings():
    # Embeddings stay on OpenAI directly — OpenRouter (the chat gateway) doesn't
    # serve an embeddings endpoint, and the chat model is user-selectable while
    # the embedding model must stay fixed per collection. Hence a dedicated key.
    kwargs = {
        'model': settings.EMBEDDING_MODEL,
        'api_key': settings.EMBEDDING_API_KEY,
    }
    if settings.EMBEDDING_BASE_URL:
        kwargs['base_url'] = settings.EMBEDDING_BASE_URL
    return OpenAIEmbeddings(**kwargs)


def _collection_name(topic):
    return f"topic_{topic.id}"


def index_document(document):
    """Read file, chunk text, embed, and upsert to Qdrant."""
    from apps.db.models import Document

    topic = document.topic
    collection = _collection_name(topic)
    client = get_qdrant_client()
    embeddings = get_embeddings()

    try:
        content = document.file.read().decode('utf-8', errors='ignore')
    except Exception as e:
        document.status = 'failed'
        document.error_message = f"Failed to read file: {e}"
        document.save()
        return

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_text(content)

    if not chunks:
        document.status = 'failed'
        document.error_message = "No text content extracted from file."
        document.save()
        return

    collections = [c.name for c in client.get_collections().collections]
    if collection not in collections:
        sample_embedding = embeddings.embed_query("test")
        client.create_collection(
            collection_name=collection,
            vectors_config=VectorParams(
                size=len(sample_embedding),
                distance=Distance.COSINE,
            ),
        )

    vectors = embeddings.embed_documents(chunks)

    points = [
        PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                "text": chunk,
                "filename": document.filename,
                "document_id": document.id,
                "chunk_index": i,
            },
        )
        for i, (chunk, vector) in enumerate(zip(chunks, vectors))
    ]

    client.upsert(collection_name=collection, points=points)

    document.status = 'indexed'
    document.chunk_count = len(chunks)
    document.error_message = ''
    document.indexed_at = timezone.now()
    document.save()


def search(topic, query, top_k=5):
    """Embed query and search Qdrant for relevant chunks."""
    collection = _collection_name(topic)
    client = get_qdrant_client()
    embeddings = get_embeddings()

    collections = [c.name for c in client.get_collections().collections]
    if collection not in collections:
        return []

    query_vector = embeddings.embed_query(query)

    results = client.query_points(
        collection_name=collection,
        query=query_vector,
        limit=top_k,
        with_payload=True,
    )

    docs = []
    for point in results.points:
        docs.append({
            "text": point.payload.get("text", ""),
            "filename": point.payload.get("filename", "unknown"),
            "document_id": point.payload.get("document_id"),
            "chunk_index": point.payload.get("chunk_index", 0),
            "score": point.score,
        })
    return docs


def delete_document(document):
    """Remove a single document's chunks from its topic's Qdrant collection.

    Matches on the ``document_id`` stored in each chunk's payload, so it leaves
    other documents in the same collection untouched.
    """
    collection = _collection_name(document.topic)
    client = get_qdrant_client()
    collections = [c.name for c in client.get_collections().collections]
    if collection not in collections:
        return
    client.delete(
        collection_name=collection,
        points_selector=FilterSelector(
            filter=Filter(
                must=[FieldCondition(
                    key="document_id",
                    match=MatchValue(value=document.id),
                )]
            )
        ),
    )


def delete_collection(topic):
    """Remove the Qdrant collection for a topic."""
    collection = _collection_name(topic)
    client = get_qdrant_client()
    collections = [c.name for c in client.get_collections().collections]
    if collection in collections:
        client.delete_collection(collection_name=collection)
