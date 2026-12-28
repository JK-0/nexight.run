# Workflow: docs/06-chat-workflow.md → "Agent Architecture > State Model"
from typing import Annotated
from pydantic import BaseModel, Field
from langgraph.graph.message import add_messages


class SQLAgentState(BaseModel):
    messages: Annotated[list, add_messages] = Field(default_factory=list)
    user_query: str = ""
    schema_context: str = ""
    db_type: str = "postgresql"
    sql_query: str = ""
    data_result: dict | None = None
    insights: str = ""
    error: str = ""


class RAGAgentState(BaseModel):
    messages: Annotated[list, add_messages] = Field(default_factory=list)
    user_query: str = ""
    collection_name: str = ""
    retrieved_docs: str = ""
    citations: list[dict] = Field(default_factory=list)
    insights: str = ""
    error: str = ""
