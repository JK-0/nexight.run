"""
Google Cloud Firestore (native mode) tools — read-only.

Firestore has no string query language, so the query tool takes a structured
filter spec (a JSON array of [field, op, value] triples) which is applied with
the SDK. Connection: FIRESTORE_PROJECT plus a service account via
FIRESTORE_SERVICE_ACCOUNT_JSON (inline JSON) or GOOGLE_APPLICATION_CREDENTIALS
env vars by default.

Dependencies: pip install google-cloud-firestore
"""

import json
import os

from mcpserver.tools._common import dump

# Firestore field-filter operators the query tool accepts.
_OPS = {"==", "!=", "<", "<=", ">", ">=", "in", "not-in", "array-contains", "array-contains-any"}


def _get_client(project="", service_account_json="", database=""):
    """Build a Firestore client; falls back to env vars / ADC for empty args."""

    from google.cloud import firestore

    sa = service_account_json or os.getenv("FIRESTORE_SERVICE_ACCOUNT_JSON", "")
    proj = project or os.getenv("FIRESTORE_PROJECT", "") or None
    db = database or os.getenv("FIRESTORE_DATABASE", "(default)")
    if sa:
        info = json.loads(sa) if isinstance(sa, str) else sa
        cred_type = info.get("type", "")
        if cred_type == "authorized_user":
            from google.oauth2.credentials import Credentials

            creds = Credentials.from_authorized_user_info(info)
            return firestore.Client(project=proj or info.get("quota_project_id"), credentials=creds, database=db)
        else:
            from google.oauth2 import service_account

            creds = service_account.Credentials.from_service_account_info(info)
            return firestore.Client(project=proj or info.get("project_id"), credentials=creds, database=db)
    return firestore.Client(project=proj, database=db)


def register(mcp):
    """Register Firestore tools onto the shared MCP instance."""

    @mcp.tool()
    def list_firestore_collections(project="", service_account_json="", database="") -> str:
        """List top-level collection IDs.

        Args:
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
            database: Firestore database ID. Leave empty for '(default)'.
        """
        client = _get_client(project, service_account_json, database)
        return dump([c.id for c in client.collections()])

    @mcp.tool()
    def sample_firestore_documents(collection: str, num_docs: int = 10, project="", service_account_json="", database="") -> str:
        """Return up to num_docs (max 100) documents from a collection — also useful to infer fields.

        Args:
            collection: Collection path to sample.
            num_docs: Documents to return (max 100, default 10).
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
            database: Firestore database ID. Leave empty for '(default)'.
        """
        num_docs = min(max(int(num_docs), 1), 100)
        client = _get_client(project, service_account_json, database)
        docs = client.collection(collection).limit(num_docs).stream()
        return dump([{"id": d.id, **d.to_dict()} for d in docs])

    @mcp.tool()
    def query_firestore_collection(collection: str, filters: str = "[]", order_by: str = "", limit: int = 25, project="", service_account_json="", database="") -> str:
        """Query a collection with structured filters; returns up to limit (max 100) documents.

        Args:
            collection: Collection path to query.
            filters: JSON array of [field, op, value] triples. op in
                == != < <= > >= in not-in array-contains array-contains-any.
                Example: '[["status","==","active"],["age",">",18]]'
            order_by: Optional field name to order by.
            limit: Max documents (max 100, default 25).
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
            database: Firestore database ID. Leave empty for '(default)'.
        """
        from google.cloud.firestore_v1.base_query import FieldFilter

        limit = min(max(int(limit), 1), 100)
        client = _get_client(project, service_account_json, database)
        q = client.collection(collection)
        for triple in json.loads(filters or "[]"):
            field, op, value = triple
            if op not in _OPS:
                raise ValueError(f"Unsupported operator {op!r}. Allowed: {sorted(_OPS)}")
            q = q.where(filter=FieldFilter(field, op, value))
        if order_by:
            q = q.order_by(order_by)
        docs = q.limit(limit).stream()
        return dump([{"id": d.id, **d.to_dict()} for d in docs])

    @mcp.tool()
    def get_firestore_document(collection: str, doc_id: str, project="", service_account_json="", database="") -> str:
        """Fetch a single document by ID.

        Args:
            collection: Collection path containing the document.
            doc_id: Document ID.
            project: GCP project ID. Leave empty to use server default.
            service_account_json: Inline service-account JSON. Leave empty to use server default.
            database: Firestore database ID. Leave empty for '(default)'.
        """
        client = _get_client(project, service_account_json, database)
        snap = client.collection(collection).document(doc_id).get()
        if not snap.exists:
            return dump({"error": f"Document {doc_id!r} not found in {collection!r}"})
        return dump({"id": snap.id, **snap.to_dict()})
