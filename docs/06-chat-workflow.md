# 06 — Chat & Agent Workflow

## Overview

The chat system uses **HTMX** for real-time-like interactions without WebSockets. Users ask natural language questions, which are routed through a LangGraph-based SQL agent that generates SQL, executes it, and produces insights.

## End-to-End Flow Diagram

```
┌──────────────┐        ┌──────────────┐        ┌──────────────┐        ┌──────────────┐
│   Browser    │        │    Django     │        │  SQL Agent   │        │   Database   │
│  (HTMX)     │        │   (Views)     │        │ (LangGraph)  │        │ (Snowflake/  │
│              │        │              │        │              │        │  PostgreSQL) │
└──────┬───────┘        └──────┬───────┘        └──────┬───────┘        └──────┬───────┘
       │                       │                       │                       │
       │  Click topic          │                       │                       │
       │  (hx-get)            │                       │                       │
       │──────────────────────>│                       │                       │
       │                       │                       │                       │
       │  ← panel.html        │                       │                       │
       │    (chat UI)          │                       │                       │
       │                       │                       │                       │
       │  POST /chat/{id}/send │                       │                       │
       │  { question }         │                       │                       │
       │──────────────────────>│                       │                       │
       │                       │                       │                       │
       │                       │  [1] Save user msg    │                       │
       │                       │                       │                       │
       │                       │  [2] query_topic()    │                       │
       │                       │──────────────────────>│                       │
       │                       │                       │                       │
       │                       │                       │  [3] Generate SQL     │
       │                       │                       │                       │
       │                       │                       │  [4] Execute SQL      │
       │                       │                       │──────────────────────>│
       │                       │                       │                       │
       │                       │                       │  ← DataFrame          │
       │                       │                       │<──────────────────────│
       │                       │                       │                       │
       │                       │                       │  [5] Generate insights│
       │                       │                       │                       │
       │                       │  ← result dict        │                       │
       │                       │<──────────────────────│                       │
       │                       │                       │                       │
       │                       │  [6] Save assistant   │                       │
       │                       │      message          │                       │
       │                       │                       │                       │
       │  ← messages.html      │                       │                       │
       │    (re-rendered list) │                       │                       │
       │<──────────────────────│                       │                       │
       │                       │                       │                       │
       │  Browser scrolls to   │                       │                       │
       │  bottom of chat       │                       │                       │
```

## Detailed Steps

### Step 1: Load Chat Panel

**Trigger:** User clicks a topic in the sidebar (`dashboard.html`)
**HTMX:** `hx-get="/chat/{topic_id}/"` → swaps `#chat-container`

**View:** `apps/web/views/chat.py → chat_panel(request, topic_id)`

```python
def chat_panel(request, topic_id):
    topic = get_object_or_404(Topic, id=topic_id, status='active')
    chat, _ = Chat.objects.get_or_create(topic=topic, user=request.user)
    thread = chat.threads.filter(is_active=True).first()
    if not thread:
        thread = ChatThread.objects.create(chat=chat)
    messages = thread.messages.order_by('created_at')
    return render(request, 'web/chat/panel.html', {...})
```

**Returns:** `chat/panel.html` with:
- Topic header (name + description)
- Message list (existing conversation history)
- Input form with HTMX POST

---

### Step 2: Send Message

**Trigger:** User submits question in chat form
**HTMX:** `hx-post="/chat/{topic_id}/send/"` → swaps `#message-list`

**View:** `apps/web/views/chat.py → send_message(request, topic_id)`

```python
def send_message(request, topic_id):
    question = request.POST.get('question', '').strip()

    # [1] Save user message
    ChatMessage.objects.create(thread=thread, role='user', content=question)

    # [2] Call agent service
    result = query_topic(topic, question)

    # [3] Build assistant response
    metadata = {}
    if result.get('sql_query'):
        metadata['sql'] = result['sql_query']
    if result.get('data_result'):
        metadata['data'] = result['data_result']

    # [4] Save assistant message
    ChatMessage.objects.create(
        thread=thread, role='assistant',
        content=response_text, metadata=metadata
    )

    # [5] Re-render all messages
    messages = thread.messages.order_by('created_at')
    return render(request, 'web/chat/messages.html', {'messages': messages})
```

---

### Step 3: Agent Service Routing

**Entry:** `apps/agents/service.py → query_topic(topic, question)`

```
query_topic(topic, question)
    |
    +-- topic.kind == 'structured' AND topic.connection exists?
    |       |
    |       +--> Yes: _query_sql_agent(topic, question)
    |       +--> No:  Return "no connection configured" message
    |
    v
_query_sql_agent(topic, question):
    [1] get_llm()               → ChatOpenAI instance
    [2] _build_schema_context() → Formatted table/column text
    [3] SimpleSQLAgent(...)      → Create agent
    [4] agent.invoke(question)   → Run graph
    [5] Return {insights, sql_query, data_result, error}
```

**Schema Context Format:**
```
TABLE orders: id (INTEGER), customer_id (INTEGER), total (NUMERIC), created_at (TIMESTAMP)
TABLE customers: id (INTEGER), name (VARCHAR), email (VARCHAR), region (VARCHAR)
```

---

### Step 4: SQL Agent Pipeline

**Class:** `apps/agents/sql_agent.py → SimpleSQLAgent`

```
LangGraph: START --> orchestrator --> END

orchestrator(state: SQLAgentState):
    |
    +-- [1] _generate_sql(question, schema_context)
    |       |
    |       v
    |   Build prompt: SQL_GENERATION_PROMPT + schema + db_type + question
    |   Call LLM: llm.invoke([HumanMessage(content=prompt)])
    |   Clean response: Strip markdown fences if present
    |   Return: raw SQL string
    |       |
    |       +--> Empty SQL? Return error response early
    |
    +-- [2] execute_sql(connection, sql)
    |       |
    |       v
    |   get_engine(connection) → SQLAlchemy engine
    |   pd.read_sql(sql, engine) → DataFrame
    |   Return: {columns, rows (max 100), row_count}
    |       |
    |       +--> Exception? Return error with SQL shown
    |
    +-- [3] _generate_insights(question, sql, data)
            |
            v
        Build prompt: INSIGHTS_PROMPT + question + sql + data_sample
        Data sample: first 20 rows, max 3000 chars (JSON)
        Call LLM for analysis
        Return: "Key Findings:\n...\n\nSummary:\n..."
            |
            +--> Exception? Fallback: "Query returned N rows."
```

---

### Step 5: Message Rendering

**Template:** `templates/web/chat/messages.html`

```
For each message:
    |
    +-- role == 'user':
    |       Right-aligned, blue background (bg-primary-600)
    |       Content: linebreaksbr filter
    |
    +-- role == 'assistant':
            Left-aligned, white background with border
            Content: linebreaksbr filter
            |
            +-- metadata.sql exists?
            |       <details> → "Show SQL"
            |       <pre> with syntax highlighting (dark bg, green text)
            |
            +-- metadata.data exists?
                    <details> → "Show Data (N rows)"
                    <table> showing first 10 rows
                    Custom filter: dict_get for row[column]
```

---

## Agent Architecture

### State Model

```python
# apps/agents/state.py
class SQLAgentState(BaseModel):
    messages: list = []           # LangGraph message history
    user_query: str = ""          # The user's question
    schema_context: str = ""      # Formatted table schema
    db_type: str = "postgresql"   # Database type for SQL dialect
    sql_query: str = ""           # Generated SQL (output)
    data_result: dict | None      # Execution result (output)
    insights: str = ""            # LLM analysis (output)
    error: str = ""               # Error message if failed
```

### LLM Configuration

```python
# apps/agents/llm.py
def get_llm():
    return ChatOpenAI(
        model=settings.LLM_MODEL,        # default: gpt-4o-mini
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,  # optional proxy
        temperature=0                     # deterministic
    )
```

### Database Connector

```python
# apps/agents/db_connector.py

get_engine(connection):
    PostgreSQL → postgresql://user:pass@host:5432/db
    MySQL     → mysql+pymysql://user:pass@host:3306/db
    Snowflake → snowflake://user:pass@account/db/schema?warehouse=X

introspect_schema(connection):
    SQLAlchemy Inspector → {table_name: [{name, type, nullable}]}

execute_sql(connection, sql_query):
    pd.read_sql(sql, engine) → {columns, rows (max 100), row_count}
```

### Prompts

```python
# apps/agents/prompts.py

SQL_GENERATION_PROMPT:
    Input: schema_context, db_type, question
    Rules: Only use given tables/columns, no markdown, LIMIT 100, standard SQL
    Output: Raw SQL query

INSIGHTS_PROMPT:
    Input: question, sql, row_count, sample_count, data_sample
    Output: Key Findings (2-3 bullets) + Summary (one sentence)
```

### Vector Store (RAG)

```python
# apps/agents/vector_store.py

get_qdrant_client():
    QdrantClient(url=settings.QDRANT_URL)

get_embeddings():
    OpenAIEmbeddings(model=settings.EMBEDDING_MODEL, api_key=settings.LLM_API_KEY)

index_document(document):
    [1] Read file content (UTF-8)
    [2] Split into chunks (1000 chars, 200 overlap)
    [3] Create/get Qdrant collection "topic_{topic.id}"
    [4] Embed chunks → upsert as points with metadata
    [5] Update document status to 'indexed'

search(topic, query, top_k=5):
    [1] Embed query
    [2] Search Qdrant collection
    [3] Return [{text, filename, score, ...}]
```

---

## RAG Agent Pipeline

**Class:** `apps/agents/rag_agent.py → RAGAgent`

```
LangGraph: START --> retriever --> generator --> END

retriever(state: RAGAgentState):
    |
    +-- search(topic, user_query, top_k=5)
    |       Embed query → Qdrant similarity search
    |       Return ranked document chunks with scores
    |
    +-- Format context:
    |       [Document 1: filename.txt]
    |       chunk content...
    |       ---
    |       [Document 2: report.pdf]
    |       chunk content...
    |
    +-- Build citations:
            [{source, filename, content (200 chars), relevance, score}]
            relevance = "primary" if score >= 0.7, else "supporting"

generator(state: RAGAgentState):
    |
    +-- Build prompt: RAG_ANSWER_PROMPT + context + question
    |       Rules: Only use document content, cite sources, be concise
    |
    +-- LLM generates answer with source references
    |
    +-- Return: {insights: "answer text", citations: [...]}
```

### RAG State Model

```python
class RAGAgentState(BaseModel):
    messages: list = []
    user_query: str = ""
    collection_name: str = ""      # "topic_{id}"
    retrieved_docs: str = ""       # formatted context for LLM
    citations: list[dict] = []    # source metadata
    insights: str = ""            # LLM answer
    error: str = ""
```

### RAG Message Metadata

```json
{
    "citations": [
        {
            "source": "Document 1",
            "filename": "quarterly_report.pdf",
            "content": "Revenue grew 15% year-over-year...",
            "relevance": "primary",
            "score": 0.89
        }
    ]
}
```

### Document Upload & Indexing (Django Admin)

```
Admin uploads document to Topic (kind=unstructured)
    |
    v
Document model created (status: pending, file stored in media/)
    |
    v
Admin selects "Index documents" action
    |
    v
index_document(document):
    [1] Read file → text
    [2] Chunk with RecursiveCharacterTextSplitter
    [3] Embed chunks via OpenAI text-embedding-3-small
    [4] Upsert to Qdrant collection "topic_{topic.id}"
    [5] Update: status=indexed, chunk_count=N
```

---

## HTMX Integration Pattern

### Dashboard → Chat Panel Loading

```html
<!-- dashboard.html: Topic button -->
<button
    hx-get="{% url 'chat_panel' topic.id %}"
    hx-target="#chat-container"
    hx-swap="innerHTML">
    {{ topic.name }}
</button>

<!-- dashboard.html: Chat container (target) -->
<main id="chat-container">
    <!-- panel.html gets swapped in here -->
</main>
```

### Chat → Send Message

```html
<!-- chat/panel.html: Input form -->
<form
    hx-post="{% url 'send_message' topic.id %}"
    hx-target="#message-list"
    hx-swap="innerHTML"
    hx-on::after-request="this.reset(); scrollToBottom();">
    <input name="question" ... />
    <button type="submit">Send</button>
</form>
```

### HTMX Swap Behavior

| Action | URL | Target | Swap | Effect |
|--------|-----|--------|------|--------|
| Click topic | GET `/chat/{id}/` | `#chat-container` | innerHTML | Load entire chat panel |
| Send message | POST `/chat/{id}/send/` | `#message-list` | innerHTML | Re-render all messages |

---

## Data Models

### Relationships

```
User ←──── Topic (FK: created_by)
   |           |
   |           ├── Connection (FK from Topic, nullable, for SQL topics)
   |           ├── Document[] (FK to Topic, for RAG topics)
   |           |
   └─── Chat (unique: topic + user)
              |
              └── ChatThread (FK: chat, is_active flag)
                    |
                    └── ChatMessage (FK: thread)
                          ├── role: 'user' | 'assistant'
                          ├── content: str (insights/question text)
                          └── metadata: JSON {sql, data, citations}
```

### Message Metadata Schema

```json
{
    "sql": "SELECT region, SUM(total) FROM orders GROUP BY region",
    "data": {
        "columns": ["region", "total"],
        "rows": [
            {"region": "APAC", "total": 1250000},
            {"region": "EMEA", "total": 980000}
        ],
        "row_count": 5
    }
}
```

---

## Error Handling

```
Error at any stage → graceful degradation:

SQL generation fails:
    → insights = "I wasn't able to understand how to query this data."
    → error = "Could not generate SQL for this question."

SQL execution fails:
    → insights = "SQL execution failed: {error details}"
    → sql_query still shown (so user can debug)

Insight generation fails:
    → fallback: "Query returned {row_count} rows."
    → sql + data still shown normally

No connection configured:
    → insights = "This topic doesn't have a database connection configured."
```

---

## File Reference

| Purpose | File Path |
|---------|-----------|
| Chat views | `apps/web/views/chat.py` |
| Agent routing | `apps/agents/service.py` |
| SQL agent | `apps/agents/sql_agent.py` |
| RAG agent | `apps/agents/rag_agent.py` |
| Agent state | `apps/agents/state.py` |
| LLM config | `apps/agents/llm.py` |
| DB connector | `apps/agents/db_connector.py` |
| Vector store | `apps/agents/vector_store.py` |
| Prompts | `apps/agents/prompts.py` |
| Future tools | `apps/agents/tools.py` |
| Chat panel template | `templates/web/chat/panel.html` |
| Messages template | `templates/web/chat/messages.html` |
| Dashboard (sidebar) | `templates/web/dashboard.html` |
