# Workflow: docs/07-application-workflow.md → "Extension Points"
from langchain_core.tools import tool


@tool
def generate_sql(question: str, schema_context: str, db_type: str) -> str:
    """Generate SQL from natural language question using schema context."""
    # Used by future ReAct agent. Currently SQL gen is inline in SimpleSQLAgent.
    pass


@tool
def run_sql(sql_query: str) -> dict:
    """Execute SQL query and return results."""
    pass


@tool
def data_insights(question: str, sql: str, data: str) -> str:
    """Generate business insights from query results."""
    pass
