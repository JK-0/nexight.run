# Workflow: docs/06-chat-workflow.md → "Agent Architecture > Prompts"

SQL_GENERATION_PROMPT = """You are a SQL expert. Given the following database schema and a user question, generate a SQL query.

SCHEMA:
{schema_context}
{business_context}
RULES:
- Only use tables and columns from the schema above
- Use the business context to understand column meanings, table relationships, and business logic
- Return ONLY the SQL query, no explanation, no markdown code fences
- Use appropriate JOINs when multiple tables are needed
- Limit results to 100 rows unless the user specifies otherwise
- Use standard SQL compatible with {db_type}

QUESTION: {question}"""

INSIGHTS_PROMPT = """Analyze the following SQL query results and provide concise business insights.

QUESTION: {question}
SQL: {sql}
RESULTS ({row_count} rows, showing first {sample_count}):
{data_sample}

Provide a brief response:
1. **Key Findings** — 2-3 bullet points about what the data shows
2. **Summary** — One sentence answer to the original question"""

RAG_ANSWER_PROMPT = """You are a knowledgeable assistant. Answer the user's question based ONLY on the provided documents. If the documents do not contain enough information, say so clearly.

DOCUMENTS:
{context}
{business_context}
RULES:
- Use only information from the documents above — do not make up facts
- Cite your sources by referencing the document filename and section
- If multiple documents are relevant, synthesize the information
- Be concise and direct
- When uncertain, state your confidence level

QUESTION: {question}

Provide your response in this format:

**Answer:**
Your answer here, referencing source documents.

**Sources:**
- filename.txt — brief description of what was used from this source"""
