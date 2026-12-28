# Workflow: docs/06-chat-workflow.md → "Step 3: Agent Service Routing"
from django.conf import settings

from .sql_agent import SimpleSQLAgent
from .rag_agent import RAGAgent
from .llm import get_llm
from .errors import friendly_llm_error


def query_topic(topic, question, model=None):
    """Route question to appropriate agent based on topic kind.

    ``model`` is an optional per-chat OpenRouter model override (temporary, not
    persisted). When absent it falls back to the topic's stored default; get_llm
    validates whatever it receives, so an unknown value safely degrades.

    Any LLM/provider failure (rate-limit, bad model, auth, …) is converted to a
    plain-language message so the chat tells the user to try a different model
    instead of surfacing a raw traceback.
    """
    model = model or topic.llm_model
    try:
        if topic.kind == 'structured' and topic.connection:
            return _query_sql_agent(topic, question, model)
        if topic.kind == 'unstructured':
            return _query_rag_agent(topic, question, model)
        if topic.kind == 'mcp':
            return _query_mcp_agent(topic, question, model)
        return {
            "insights": "This topic doesn't have a database connection configured.",
            "sql_query": None,
            "data_result": None,
            "error": "",
        }
    except Exception as e:
        # Report the real error to Sentry (no-op if Sentry isn't configured) so
        # failures aren't hidden by the friendly message the user sees.
        import sentry_sdk
        sentry_sdk.capture_exception(e)
        return {
            "insights": "",
            "sql_query": None,
            "data_result": None,
            "error": friendly_llm_error(e, model or settings.LLM_MODEL),
        }


def _query_sql_agent(topic, question, model=None):
    llm = get_llm(model)
    connection = topic.connection
    schema_context = _build_schema_context(connection, topic.selected_tables)
    db_type = connection.connection_type

    agent = SimpleSQLAgent(
        llm=llm,
        connection=connection,
        schema_context=schema_context,
        db_type=db_type,
        business_context=topic.business_context or '',
    )
    result = agent.invoke(question)

    return {
        "insights": result.get("insights", ""),
        "sql_query": result.get("sql_query", ""),
        "data_result": result.get("data_result"),
        "error": result.get("error", ""),
    }


def _query_rag_agent(topic, question, model=None):
    llm = get_llm(model)
    agent = RAGAgent(llm=llm, topic=topic)
    result = agent.invoke(question)

    return {
        "insights": result.get("insights", ""),
        "sql_query": None,
        "data_result": None,
        "citations": result.get("citations", []),
        "error": result.get("error", ""),
    }


def _query_mcp_agent(topic, question, model=None):
    llm = get_llm(model)
    from .mcp_agent import MCPAgent
    agent = MCPAgent(llm=llm, topic=topic)
    result = agent.invoke(question)
    return {
        "insights": result.get("insights", ""),
        "sql_query": None,
        "data_result": None,
        "error": result.get("error", ""),
    }


def _build_schema_context(connection, selected_tables=None):
    """Format schema metadata as text for LLM prompt."""
    schema = connection.config.get('schema_metadata', {})
    if not schema:
        return "No schema information available."
    if selected_tables:
        schema = {t: cols for t, cols in schema.items() if t in selected_tables}
    lines = []
    for table, columns in schema.items():
        cols = ", ".join(f"{c['name']} ({c['type']})" for c in columns)
        lines.append(f"TABLE {table}: {cols}")
    return "\n".join(lines)
