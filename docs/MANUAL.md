# Nexight Product Manual

What Nexight is, how it works, what it runs on, and how to configure and operate it.

| | |
|---|---|
| **Product** | Nexight, a chat interface for databases, documents and tools |
| **Live site** | https://nexight.run |
| **Source** | https://github.com/JK-0/nexight.run |
| **Maintainer** | Jignesh Kotadiya ([@JK-0](https://github.com/JK-0)) |
| **License** | MIT (code). The hosted service is covered by its [Terms](https://nexight.run/terms/) and [Privacy Policy](https://nexight.run/privacy/). |
| **Last updated** | 28 December 2026 |

The diagrams use [Mermaid](https://mermaid.js.org), which GitHub renders automatically.

## Index

1. [Product overview](#1-product-overview)
2. [User workflow](#2-user-workflow)
3. [System architecture](#3-system-architecture)
4. [Request flows](#4-request-flows)
5. [Data model](#5-data-model)
6. [MCP server and connectors](#6-mcp-server-and-connectors)
7. [Tech stack](#7-tech-stack)
8. [Configuration reference](#8-configuration-reference)
9. [Build and deployment](#9-build-and-deployment)
10. [Cloud architecture and cost](#10-cloud-architecture-and-cost)
11. [Operations](#11-operations)
12. [Security and privacy](#12-security-and-privacy)
13. [Limitations](#13-limitations)
14. [Glossary](#14-glossary)
15. [Detailed guides](#15-detailed-guides)

---

## 1. Product overview

Nexight answers questions about your data in plain English. You connect a source, create a topic for it, and chat.

| Feature | Details |
|---|---|
| Passwordless sign-in | A 6-digit code sent by email, valid for 10 minutes and usable once |
| SQL topics | Generates SQL for PostgreSQL, MySQL or Snowflake, runs it, and explains the result |
| Document topics | Searches uploaded text documents and answers with citations |
| Tool topics | Calls tools for one of 14 services through the MCP server |
| Table selection | A SQL topic can be limited to the tables you pick |
| Business context | Free text that tells the model what your columns and terms mean |
| Model choice | Per topic, or for a single chat |
| Threads | Each topic keeps its conversations |
| MCP access | Other MCP clients can use the same tools with an API key |

---

## 2. User workflow

```mermaid
flowchart TD
    A([Sign in with an email code]) --> B[Add a connection]
    B --> C[Create a topic]
    C --> D{Kind?}
    D -- Structured --> E[Choose connection and tables]
    D -- Unstructured --> F[Upload documents]
    D -- MCP --> G[Choose service and connection]
    E & F & G --> H[Ask a question]
    H --> I[Answer, with the SQL and data<br/>or the citations behind it]
    I --> H
```

Document topics don't need a connection.

---

## 3. System architecture

```mermaid
flowchart LR
    U["Browser"] --> WEB
    X["MCP clients"] --> MCP
    subgraph APP["One image, three roles (RUN_MODE)"]
        WEB["Web app<br/>Django + Gunicorn"]
        MCP["MCP server<br/>FastAPI + Uvicorn"]
        REP["Daily report<br/>scheduled job"]
    end
    WEB --> SQL["SQL sources"]
    WEB --> VEC["Qdrant"]
    WEB --> LLM["OpenRouter / OpenAI"]
    WEB --> MCP
    MCP --> SRC["14 services"]
    WEB & MCP --> DB[("App database")]
    WEB --> S3["File storage"]
    WEB & REP --> MAIL["Email"]
```

| Component | Where | Responsibility |
|---|---|---|
| **Web app** | `apps/web`, `templates/web` | Pages, sign-in, connections, topics and chat |
| **Agents** | `apps/agents` | Turn a question into an answer; one agent per kind of topic |
| **MCP server** | `mcpserver` | Exposes each service's tools at `/mcp/<service>/mcp` |
| **Models and commands** | `apps/db` | Database models, admin, `runmcp`, `dailyreport` |

**Why it's built this way**

- **Server-rendered pages with HTMX** keep the interface in Django templates, with no JavaScript build.
- **A separate MCP server** lets the site and external clients use the same tools.
- **No local state in production** means containers can stop and start freely, so the apps can scale to zero.

---

## 4. Request flows

### 4.1 Sign-in

```mermaid
sequenceDiagram
    actor U as User
    participant W as Web app
    participant D as Database
    participant M as Email
    U->>W: Email address
    W->>D: Find or create user, store a 6-digit code
    W->>M: Send the code
    U->>W: Code
    W->>D: Check it's the latest, unused and under 10 minutes old
    W-->>U: Session cookie, dashboard
```

### 4.2 SQL topic

```mermaid
sequenceDiagram
    actor U as User
    participant W as Web app
    participant L as Model
    participant S as Your database
    U->>W: Question
    W->>L: Question + table schema + business context
    L-->>W: SQL
    W->>S: Run the SQL
    S-->>W: Rows (first 100 kept)
    W->>L: Question + SQL + up to 20 sample rows
    L-->>W: Explanation
    W-->>U: Explanation, SQL and data
```

### 4.3 Document topic

- **Upload:** the file is stored, read as text, split into chunks of 1,000 characters with an overlap of 200, embedded, and saved in the topic's own Qdrant collection.
- **Question:** the question is embedded, the 5 closest chunks are found, and the model answers from them with citations.

### 4.4 MCP topic

```mermaid
sequenceDiagram
    participant W as MCP agent
    participant L as Model
    participant M as MCP server
    participant S as Service
    W->>M: List tools (internal API key)
    loop Up to 10 rounds
        W->>L: Question, tools, results so far
        L-->>W: Tool call, or the final answer
        W->>M: Tool call + credentials added by the server
        M->>S: Query
        S-->>W: Result
    end
```

The credentials are merged into the call after the model has chosen the tool, so they aren't in the prompt.

---

## 5. Data model

```mermaid
erDiagram
    USER ||--o{ CONNECTION : owns
    USER ||--o{ TOPIC : creates
    USER ||--o{ OTPTOKEN : "signs in with"
    USER ||--o{ MCPAPIKEY : owns
    CONNECTION |o--o{ TOPIC : "used by"
    TOPIC ||--o{ DOCUMENT : has
    TOPIC ||--o{ CHAT : has
    CHAT ||--o{ CHATTHREAD : has
    CHATTHREAD ||--o{ CHATMESSAGE : has
```

| Model | Holds |
|---|---|
| `Connection` | Type and configuration, including credentials, plus the schema read from SQL sources |
| `Topic` | Name, kind, connection, chosen tables, model, business context, MCP configuration |
| `Document` | The uploaded file and its indexing status |
| `Chat`, `ChatThread`, `ChatMessage` | Conversations. Messages keep the SQL, data or citations behind an answer. |
| `OTPToken` | Login codes |
| `MCPAPIKey` | Keys for the MCP server and the services each may use |

---

## 6. MCP server and connectors

| Path | Access | Purpose |
|---|---|---|
| `/health` | Public | Status and enabled services |
| `/list/mcp` | Public | Endpoint list |
| `/stats` | Public | Tool names per service |
| `/mcp/<service>/mcp` | API key | The MCP endpoint (streamable HTTP) |

| Service | Tools | Service | Tools |
|---|---|---|---|
| `snowflake` | 13 | `dynamodb` | 4 |
| `tableau` | 7 | `firestore` | 4 |
| `cloudwatch` | 5 | `cosmosdb` | 3 |
| `mongodb` | 5 | `jira` | 3 |
| `azuresql` | 4 | `qdrant` | 3 |
| `bigquery` | 4 | `realtimedb` | 3 |
| `mysql` | 4 | `postgres` | 4 |

API keys are created in Django admin. A key can be limited to certain services; a key with no services listed can use all of them. When `runmcp` starts, it creates the internal key that the web app uses, which requires at least one superuser.

---

## 7. Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| Web | Django 6, Gunicorn, WhiteNoise |
| Interface | Django templates, Tailwind CSS (CDN), HTMX, Alpine.js |
| AI | LangChain, LangGraph; OpenRouter for chat, OpenAI for embeddings |
| MCP | MCP Python SDK, FastAPI, Uvicorn |
| Data | PostgreSQL or SQLite, SQLAlchemy, pandas, Qdrant |
| Files and email | Backblaze B2 (S3-compatible), Resend |
| Monitoring | Azure Monitor, Log Analytics, Sentry (optional) |
| Hosting | Azure Container Apps, GitHub Container Registry, GitHub Actions |

Exact versions are in [`uv.lock`](../uv.lock).

---

## 8. Configuration reference

Locally, settings come from `.env`; copy [`.env.example`](../.env.example), which lists them all. In production, they come from GitHub: **secrets** for sensitive values, **variables** for the rest.

| Setting | In GitHub | Purpose |
|---|---|---|
| `SECRET_KEY` | Secret | Django signing key. Changing it signs everyone out. |
| `DATABASE_URL` | Secret | PostgreSQL URL. Blank uses SQLite, for local use only. |
| `RESEND_API_KEY` | Secret | Sends login codes, contact messages and the daily report |
| `LLM_API_KEY` | Secret | OpenRouter key for chat |
| `EMBEDDING_API_KEY` | Secret | OpenAI key for embeddings |
| `QDRANT_URL`, `QDRANT_API_KEY` | Secret | Document search |
| `B2_KEY_ID`, `B2_APPLICATION_KEY` | Secret | Uploaded files |
| `SENTRY_DSN` | Secret, optional | Error reporting |
| `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | Secret | Deployment sign-in, without a stored password |
| `GHCR_PULL_TOKEN` | Secret | Lets Azure pull the private image; needs only `read:packages` |
| `SITE_NAME`, `WEB_DOMAIN`, `MCP_DOMAIN` | Variable | Name and domains |
| `DEFAULT_FROM_EMAIL`, `REPORT_TO` | Variable | Email sender, and the daily report's recipient |
| `LLM_MODEL`, `LLM_BASE_URL`, `EMBEDDING_MODEL` | Variable | Models and chat endpoint |
| `B2_BUCKET_NAME`, `B2_ENDPOINT` | Variable | Storage location |
| `GA_MEASUREMENT_ID` | Variable, optional | Google Analytics, loaded only after cookie consent |
| `SUPPORT_EMAIL` | Variable, optional | Where the contact form delivers. Set it if you run your own copy. |

The pipeline works out `DEBUG`, `SITE_URL`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `MCP_SERVER_URL` itself.

**Local only:** `EMAIL_BACKEND` (the console backend prints emails) and `DATABASE_PATH` (SQLite file location).

Changing `EMBEDDING_MODEL` means re-indexing every document, because embeddings from different models can't be compared.

---

## 9. Build and deployment

```mermaid
flowchart LR
    A[Push to master] --> B[Check settings]
    B --> C[Build image]
    C --> D[Push to private GHCR]
    D --> E[Run migrations]
    E --> F[Update web, MCP and report job]
    F --> G[Remove old images]
```

- [`deploy.yml`](../.github/workflows/deploy.yml) deploys. It stops before changing anything if a required setting is missing.
- [`free-tier-guard.yml`](../.github/workflows/free-tier-guard.yml) runs every 6 hours and protects the free allowance.
- **To change a setting:** update it in GitHub, then run **Deploy** from the Actions tab. Every deployment applies all settings again.

First-time setup is in the [deployment guide](08-azure-deployment.md).

---

## 10. Cloud architecture and cost

| Service | Used for | Cost |
|---|---|---|
| Azure Container Apps | Web app, MCP server, daily report | Monthly free allowance, then billed |
| Log Analytics | Container logs | Free ingestion allowance, then billed |
| Neon, Qdrant Cloud, Backblaze B2, Resend | Database, vectors, files, email | Free tiers |
| GitHub Actions, GHCR | Pipeline and image | Free for this usage |
| OpenRouter, OpenAI | Chat and embeddings | Pay per use |

### Staying in the Azure allowance

Each subscription gets 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests free each month. Each app uses at most one replica with 0.25 vCPU and 0.5 GiB, and stops when idle. That gives about **200 hours of running time a month**, shared by both apps.

Azure bills usage beyond the allowance instead of stopping. The guard therefore stops both apps at 80%, and starts them again at the first check of the next month (UTC). It isn't an absolute cap: checks are 6 hours apart, and GitHub can delay them. Set an Azure budget alert as well.

Billing data can't be used for this, because Azure leaves free usage out of it. The guard and the daily report both measure running time from live metrics instead.

---

## 11. Operations

| Task | How |
|---|---|
| Check usage now | **Actions → Free tier guard → Run workflow**, with "Only report usage" ticked |
| Read logs | `az containerapp logs show -n nexight-web -g nexight-rg --follow` |
| Preview the daily report | `uv run python manage.py dailyreport --dry-run` (needs `az login`) |
| Rotate a key | Update the GitHub secret, then run **Deploy** |
| Revoke an MCP key | Django admin → **MCP API keys** → clear **Is active** |
| Roll back | Revert the commit and push. Migrations aren't reversed automatically. |

The daily report is sent at 02:30 UTC with usage, response codes, top pages and top user agents. If a measurement fails, it says **INCOMPLETE** instead of showing zero.

---

## 12. Security and privacy

**In place**

- Login codes allow 5 guesses each and 10 codes an hour per user.
- Pages, connections, topics and chats are filtered by the signed-in user.
- Traffic uses HTTPS, and session cookies are HTTPS-only in production.
- MCP endpoints need an API key, which can be limited to certain services.
- MCP tools for query languages check that a statement starts with a read-only keyword, and results are capped.
- Error reports exclude personal data and local variables.
- Deployment uses short-lived sign-in (OIDC) instead of a stored Azure password.

**What you need to know**

- **Use read-only accounts.** The SQL agent runs the SQL the model writes, with the rights of the account you connect. The account's permissions are the real safeguard.
- **Credentials are not encrypted by the application.** They are stored in the application database, so protect that database and its backups.
- **Data goes to model providers.** SQL topics send the schema and up to 20 sample rows. Document topics send the matching passages. MCP topics send tool results. Free models may log or train on prompts, so don't use them for sensitive data.

To report a vulnerability, use the [contact page](https://nexight.run/contact/) instead of a public issue.

---

## 13. Limitations

- Documents are read as plain text. PDF and Word files aren't parsed.
- Answers arrive in one piece; there is no streaming.
- Each question is answered on its own. Earlier messages in the thread aren't sent to the model.
- Topics can't be shared between accounts.
- The first request after an idle period is slower while a container starts.
- Automated tests cover sign-in only so far.

---

## 14. Glossary

| Term | Meaning |
|---|---|
| **Agent** | Code that lets a language model work through a task, such as writing and running a query |
| **Embedding** | A list of numbers that represents a text's meaning, used to find similar text |
| **MCP** | Model Context Protocol, a standard way to offer tools to AI applications |
| **RAG** | Retrieval-augmented generation: finding relevant text first, then answering from it |
| **Replica** | One running copy of a container |
| **Topic** | One subject you chat about, with its own source and settings |

---

## 15. Detailed guides

- [Project structure](01-project-structure.md)
- [Authentication](02-authentication-workflow.md)
- [Templates and UI](03-templates-and-ui.md)
- [Django admin](04-django-admin.md)
- [URL routes](05-url-routes.md)
- [Chat and agents](06-chat-workflow.md)
- [Application workflow](07-application-workflow.md)
- [Azure deployment](08-azure-deployment.md)
- [MCP connectors](09-database-mcp-connectors.md)
- [Error reporting](error-reporting.md)
