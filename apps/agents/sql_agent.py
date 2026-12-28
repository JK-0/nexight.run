# Workflow: docs/06-chat-workflow.md → "Step 4: SQL Agent Pipeline"
import json
from langgraph.graph import StateGraph, START, END
from langchain_core.messages import HumanMessage

from .state import SQLAgentState
from .prompts import SQL_GENERATION_PROMPT, INSIGHTS_PROMPT
from .db_connector import execute_sql


class SimpleSQLAgent:
    """LangGraph SQL agent: generate SQL → execute → insights."""

    def __init__(self, llm, connection, schema_context, db_type='postgresql', business_context=''):
        self.llm = llm
        self.connection = connection
        self.schema_context = schema_context
        self.db_type = db_type
        self.business_context = business_context
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(SQLAgentState)
        graph.add_node("orchestrator", self._orchestrator)
        graph.add_edge(START, "orchestrator")
        graph.add_edge("orchestrator", END)
        return graph.compile()

    def _generate_sql(self, question, schema_context):
        biz = f"\nBUSINESS CONTEXT:\n{self.business_context}\n" if self.business_context else ""
        prompt = SQL_GENERATION_PROMPT.format(
            schema_context=schema_context,
            business_context=biz,
            db_type=self.db_type,
            question=question,
        )
        response = self.llm.invoke([HumanMessage(content=prompt)])
        sql = response.content.strip()
        # Strip markdown fences if present
        if sql.startswith("```"):
            lines = sql.split("\n")
            sql = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        return sql.strip()

    def _generate_insights(self, question, sql, data):
        sample_rows = data['rows'][:20]
        prompt = INSIGHTS_PROMPT.format(
            question=question,
            sql=sql,
            row_count=data['row_count'],
            sample_count=min(20, len(sample_rows)),
            data_sample=json.dumps(sample_rows, default=str, indent=None)[:3000],
        )
        response = self.llm.invoke([HumanMessage(content=prompt)])
        return response.content.strip()

    def _orchestrator(self, state: SQLAgentState) -> dict:
        # Step 1: Generate SQL
        sql = self._generate_sql(state.user_query, state.schema_context)
        if not sql:
            return {
                "error": "Could not generate SQL for this question.",
                "insights": "I wasn't able to understand how to query this data.",
            }

        # Step 2: Execute SQL
        try:
            data = execute_sql(self.connection, sql)
        except Exception as e:
            return {
                "sql_query": sql,
                "error": str(e),
                "insights": f"SQL execution failed: {e}",
            }

        # Step 3: Generate insights
        try:
            insights = self._generate_insights(state.user_query, sql, data)
        except Exception:
            insights = f"Query returned {data['row_count']} rows."

        return {
            "sql_query": sql,
            "data_result": data,
            "insights": insights,
        }

    def invoke(self, question: str) -> dict:
        state = SQLAgentState(
            user_query=question,
            schema_context=self.schema_context,
            db_type=self.db_type,
        )
        result = self.graph.invoke(state)
        return result
