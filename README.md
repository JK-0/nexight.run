# Nexight

[![Deploy](https://github.com/JK-0/nexight.run/actions/workflows/deploy.yml/badge.svg)](https://github.com/JK-0/nexight.run/actions/workflows/deploy.yml)
[![Live: nexight.run](https://img.shields.io/badge/live-nexight.run-2563eb)](https://nexight.run)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white)](https://www.python.org)
[![Django](https://img.shields.io/badge/Django-6-092e20?logo=django)](https://www.djangoproject.com)
[![Sponsor](https://img.shields.io/badge/%E2%99%A5-Sponsor-db61a2?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/JK-0)

**Chat with all your data.** Ask a question in plain English, and Nexight queries your database, searches your documents, or calls your tools to answer it.

**Try it: [nexight.run](https://nexight.run)** · **[Product manual](docs/MANUAL.md)**: architecture, flows, data model, configuration and operations · **[Cloud architecture and cost](#cloud-cost)**

## Using Nexight

1. Sign in with your email address. You get a 6-digit code; there are no passwords.
2. Add a **connection** to a database or service. Use a read-only account.
3. Create a **topic**, which is one subject you want to ask about.
4. Open the topic and ask your question.

There are three kinds of topic:

| Kind | What it does | What it needs |
|---|---|---|
| **Structured (SQL)** | Writes a SQL query, runs it, and explains the result. You can see the SQL and the data. | A PostgreSQL, MySQL or Snowflake connection |
| **Unstructured (RAG)** | Searches the documents you upload and answers with citations. | Text documents |
| **MCP (Tools)** | Lets the model call read-oriented tools for one service, over several steps if needed. | A connection to any of the 14 supported services |

**Supported services:** PostgreSQL, MySQL, Snowflake, Azure SQL, BigQuery, Cosmos DB, MongoDB, DynamoDB, Firestore, Firebase Realtime Database, Qdrant, Jira, CloudWatch and Tableau.

Other things to know:

- **You choose the model.** Set one per topic, or switch it for a single chat. Models are served through [OpenRouter](https://openrouter.ai).
- **Business context helps.** Describe your columns and terms in the topic settings, and the model uses that when it answers.
- **Topics and connections are private** to the account that created them.

> **Before you connect real data:** parts of your data are sent to the model provider you choose, so that it can answer. Connection credentials are stored in the application database without extra encryption, and generated SQL runs with whatever rights the account has. Always connect with a **read-only, least-privilege** account.

## How it works

```
Browser ──▶ Django web app ──┬─▶ SQL agent ──▶ your PostgreSQL / MySQL / Snowflake
            (HTMX pages)     ├─▶ RAG agent ──▶ Qdrant (document search)
                             └─▶ MCP agent ──▶ MCP server ──▶ 14 services, 66 tools
                                                   ▲
                 Claude Desktop, Cursor, … ────────┘  (with an API key)
```

- The **web app** handles sign-in, topics and chat. It picks an agent based on the kind of topic.
- The **MCP server** exposes each service as its own [Model Context Protocol](https://modelcontextprotocol.io) endpoint. Other MCP clients can use it too.
- For MCP topics, credentials are added to tool calls on the server and are **not** put in the model's prompt.

<a id="cloud-cost"></a>

## Cloud architecture and cost

The hosted site is designed to fit in the free tiers of the services it uses. AI usage is the exception.

```mermaid
flowchart LR
    U["Users"] -- HTTPS --> W
    C["MCP clients"] -- "HTTPS + API key" --> M
    subgraph ACA["Azure Container Apps (scales to zero)"]
        W["nexight-web<br/>Django"] --> M["nexight-mcp<br/>FastAPI + MCP"]
        R["nexight-daily-report<br/>scheduled job"]
    end
    W --> DB["Neon<br/>PostgreSQL"]
    M --> DB
    W --> Q["Qdrant Cloud<br/>vectors"]
    W --> B["Backblaze B2<br/>uploads"]
    W --> E["Resend<br/>email"]
    W --> L["OpenRouter + OpenAI<br/>chat + embeddings"]
    G["GitHub Actions"] -- deploy --> ACA
```

| Item | Cost |
|---|---|
| Azure Container Apps | Free up to 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month, then billed |
| Neon, Qdrant Cloud, Backblaze B2, Resend | Free tiers |
| OpenRouter and OpenAI | Pay per use; some OpenRouter models are free |
| Domain | Yearly fee |

Azure doesn't stop at the free limit, so a [scheduled workflow](.github/workflows/free-tier-guard.yml) stops the apps at 80% and starts them again the next month. Details are in the [manual](docs/MANUAL.md#10-cloud-architecture-and-cost).

## Running it yourself

### Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- An [OpenRouter](https://openrouter.ai/keys) API key for chat

### Run locally

```bash
git clone https://github.com/JK-0/nexight.run.git
cd nexight.run
cp .env.example .env       # then set SECRET_KEY and LLM_API_KEY
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

Open http://localhost:8000 and sign in with any email address. With the example settings, no email is sent: **the login code is printed in the terminal**.

By default, data is stored in a local SQLite file. Each feature needs only its own settings:

| To use | Set in `.env` |
|---|---|
| Chat and SQL topics | `LLM_API_KEY` |
| Document topics | `EMBEDDING_API_KEY`, `QDRANT_URL` and the `B2_*` storage settings |
| MCP topics | Nothing more, but start the MCP server as shown below |
| Real login emails | Remove `EMAIL_BACKEND`, then set `RESEND_API_KEY` and `DEFAULT_FROM_EMAIL` |

To use MCP topics, run the MCP server in a second terminal. Create the superuser first, because the server needs one to create its internal API key:

```bash
uv run python manage.py runmcp      # http://localhost:8080
```

### Run with Docker

This starts both the web app and the MCP server:

```bash
cp .env.example .env
docker compose build
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up
```

### Deploy

Every push to `master` deploys to Azure Container Apps through GitHub Actions. All settings come from GitHub Actions secrets and variables. To set up your own copy, follow the [deployment guide](docs/08-azure-deployment.md).

## Use it from Claude Desktop, Cursor and other MCP clients

1. In Django admin (`/admin/`), open **MCP API keys** and add a key. Choose the services it may use, such as `["postgres", "jira"]`.
2. Add the endpoint to your client:

```json
{
  "mcpServers": {
    "nexight-postgres": {
      "url": "http://localhost:8080/mcp/postgres/mcp",
      "headers": { "Authorization": "Bearer YOUR_API_KEY" }
    }
  }
}
```

The exact format depends on the client. Tools take their credentials as arguments, or from environment variables on the MCP server. See [connector details](docs/09-database-mcp-connectors.md).

## Contributing

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the setup, the code layout, and how to add a model or a connector.

## Support the project

Nexight is free and open source. If it's useful to you, you can support its development through [GitHub Sponsors](https://github.com/sponsors/JK-0). Sponsorship is optional.

## Maintainer

Nexight is created and maintained by **Jignesh Kotadiya** ([@JK-0](https://github.com/JK-0)).

## License

The code is released under the [MIT License](LICENSE). Use of the hosted service at nexight.run is covered by its [Terms](https://nexight.run/terms/) and [Privacy Policy](https://nexight.run/privacy/).
