# 07 — Application Workflow (Full System)

## Overview

This document describes the complete request lifecycle from browser to database and back, covering all major user flows in the Nexight application.

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        Browser                               │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  Django Templates + Tailwind CSS + Alpine.js + HTMX  │   │
│  └──────────────────────────────────────────────────────┘   │
└────────────────────────────┬────────────────────────────────┘
                             │ HTTP (Django sessions)
                             v
┌─────────────────────────────────────────────────────────────┐
│                     Django Application                        │
│  ┌────────┐  ┌────────────┐  ┌──────────┐  ┌───────────┐  │
│  │  URLs  │→│   Views    │→│  Forms   │  │ Decorators│  │
│  └────────┘  └─────┬──────┘  └──────────┘  └───────────┘  │
│                     │                                        │
│              ┌──────┴──────┐                                 │
│              │ Agent Service│                                 │
│              └──────┬──────┘                                 │
│                     │                                        │
│  ┌──────────────────┼────────────────────────────────────┐  │
│  │          LangGraph Agent Layer                         │  │
│  │  ┌───────────┐  ┌──────────┐  ┌───────────────────┐  │  │
│  │  │  LLM      │  │  State   │  │  DB Connector     │  │  │
│  │  │(ChatOpenAI)│  │(Pydantic)│  │  (SQLAlchemy)     │  │  │
│  │  └───────────┘  └──────────┘  └─────────┬─────────┘  │  │
│  └──────────────────────────────────────────┼────────────┘  │
│                                              │               │
│  ┌───────────────────────────────────────────┼───────────┐  │
│  │              Django ORM (SQLite)           │           │  │
│  │  User, OTPToken, Connection, Topic,       │           │  │
│  │  Chat, ChatThread, ChatMessage            │           │  │
│  └───────────────────────────────────────────┼───────────┘  │
└──────────────────────────────────────────────┼───────────────┘
                                               │
                                               v
                              ┌────────────────────────────────┐
                              │     External Databases          │
                              │  PostgreSQL / MySQL / Snowflake │
                              └────────────────────────────────┘
```

---

## 1. Landing Page Workflow

**URL:** `GET /`
**View:** `apps/web/views/public.py → landing()`
**Template:** `templates/web/public/landing.html`

```
Browser requests /
    |
    v
Django URL router → public.landing view
    |
    v
Render landing.html (extends base.html):
    - Hero section
    - Conditional CTA:
        authenticated? → "Go to Dashboard" link
        not authenticated? → "Sign in" link
```

---

## 2. Authentication Workflow

**Docs:** See `02-authentication-workflow.md` for full detail.

```
[Landing /] → Click "Sign in"
    |
    v
[GET /login/] → login_view()
    |
    v
Render login.html (step: email)
    |
    v
User submits email → [POST /login/]
    |
    v
login_view():
    [1] Rate limit check (5 per 10min per IP:email)
    [2] Get or create User (set_unusable_password)
    [3] Generate OTPToken (6-digit, 10-min expiry)
    [4] Send email (console in dev, Resend SMTP in prod)
    [5] Store user_id in session
    [6] Redirect → /login/verify/
    |
    v
[GET /login/verify/] → login_verify()
    |
    v
Render login.html (step: otp)
    |
    v
User submits 6-digit code → [POST /login/verify/]
    |
    v
login_verify():
    [1] Rate limit check (10 per 10min per IP:user)
    [2] Validate OTP (not used, not expired, matches)
    [3] Mark OTP as used
    [4] Django login() with EmailBackend
    [5] Clear session OTP data
    [6] Redirect → /dashboard/ (or /admin/ for superusers)
    |
    v
[GET /dashboard/] → Dashboard renders
```

---

## 3. Dashboard Workflow

**URL:** `GET /dashboard/`
**View:** `apps/web/views/dashboard.py → dashboard_view()`
**Template:** `templates/web/dashboard.html`
**Auth:** `@login_required_web` decorator

```
Browser requests /dashboard/
    |
    v
@login_required_web → authenticated?
    |
    +--> No: redirect to /login/
    +--> Yes: continue
    |
    v
dashboard_view():
    topics = Topic.objects.filter(status='active').order_by('name')
    |
    v
Render dashboard.html:
    ┌────────────────────────────────────────────────┐
    │  ┌─── Sidebar (w-72) ──┐  ┌── Main Area ───┐  │
    │  │                      │  │                 │  │
    │  │  Topic buttons       │  │  #chat-container│  │
    │  │  (hx-get triggers)   │  │                 │  │
    │  │                      │  │  "Select a topic│  │
    │  │  • Sales Data        │  │   to start"     │  │
    │  │  • Revenue Report    │  │                 │  │
    │  │  • Customer DB       │  │                 │  │
    │  │                      │  │                 │  │
    │  └──────────────────────┘  └─────────────────┘  │
    └────────────────────────────────────────────────┘
```

---

## 4. Chat Workflow (HTMX)

**Docs:** See `06-chat-workflow.md` for full detail.

### 4a. Load Chat Panel

```
User clicks topic in sidebar
    |
    v
HTMX: GET /chat/{topic_id}/
    hx-target="#chat-container"
    hx-swap="innerHTML"
    |
    v
chat_panel(request, topic_id):
    [1] Get topic (404 if not active)
    [2] Get or create Chat (topic + user unique pair)
    [3] Get active thread (or create new one)
    [4] Load all messages ordered by created_at
    |
    v
Render chat/panel.html → inserted into #chat-container:
    ┌─────────────────────────────────────┐
    │  Topic Header (name, description)    │
    ├─────────────────────────────────────┤
    │  #message-list                       │
    │  ┌─────────────────────────────────┐│
    │  │  messages.html (conversation)   ││
    │  └─────────────────────────────────┘│
    ├─────────────────────────────────────┤
    │  Input form (hx-post)                │
    └─────────────────────────────────────┘
```

### 4b. Ask Question → Get AI Response

```
User types question → clicks Send
    |
    v
HTMX: POST /chat/{topic_id}/send/
    hx-target="#message-list"
    hx-swap="innerHTML"
    |
    v
send_message(request, topic_id):
    |
    +-- [1] Save user message to DB
    |
    +-- [2] Call agent: query_topic(topic, question)
    |       |
    |       v
    |   _query_sql_agent(topic, question):
    |       [a] get_llm() → ChatOpenAI
    |       [b] _build_schema_context(connection)
    |       [c] SimpleSQLAgent(llm, connection, schema, db_type)
    |       [d] agent.invoke(question)
    |           |
    |           v
    |       LangGraph orchestrator:
    |           [i]   _generate_sql() → LLM → raw SQL
    |           [ii]  execute_sql()   → SQLAlchemy → {columns, rows, count}
    |           [iii] _generate_insights() → LLM → analysis text
    |       |
    |       Return: {insights, sql_query, data_result, error}
    |
    +-- [3] Save assistant message + metadata to DB
    |
    +-- [4] Re-render messages.html
    |
    v
HTMX swaps #message-list innerHTML
    |
    v
hx-on::after-request: form.reset() + scrollToBottom()
```

---

## 5. Logout Workflow

```
User clicks "Sign Out" in header dropdown
    |
    v
POST /logout/ → logout_view():
    [1] Django logout(request) → clears session
    [2] Redirect → / (landing page)
```

---

## Request Lifecycle (Generic)

```
Browser HTTP Request
    |
    v
Django Middleware Stack:
    [1] SecurityMiddleware (HTTPS headers)
    [2] WhiteNoiseMiddleware (static files)
    [3] SessionMiddleware (session cookie)
    [4] CommonMiddleware
    [5] CsrfViewMiddleware (CSRF token)
    [6] AuthenticationMiddleware (request.user)
    [7] MessageMiddleware (flash messages)
    |
    v
URL Resolution (core/urls.py → apps/web/urls.py)
    |
    v
View Decorators (@login_required_web)
    |
    v
View Function (process request, call services)
    |
    v
Template Rendering (Django template engine)
    |
    v
HTTP Response → Browser
```

---

## File Map (What Handles What)

| User Action | URL | View File | Template | Agent File |
|-------------|-----|-----------|----------|------------|
| Visit landing | `/` | `views/public.py` | `public/landing.html` | — |
| Login (email) | `/login/` | `views/auth.py` | `auth/login.html` | — |
| Login (OTP) | `/login/verify/` | `views/auth.py` | `auth/login.html` | — |
| Logout | `/logout/` | `views/auth.py` | — (redirect) | — |
| Dashboard | `/dashboard/` | `views/dashboard.py` | `dashboard.html` | — |
| Load chat | `/chat/{id}/` | `views/chat.py` | `chat/panel.html` | — |
| Send question | `/chat/{id}/send/` | `views/chat.py` | `chat/messages.html` | `agents/service.py` |

---

## Configuration Dependencies

| Component | Config Source | Key Settings |
|-----------|-------------|-------------|
| Django core | `core/settings.py` | DEBUG, SECRET_KEY, DATABASES |
| Email | `core/settings.py` | EMAIL_BACKEND, DEFAULT_FROM_EMAIL |
| LLM | `core/settings.py` | LLM_MODEL, LLM_API_KEY, LLM_BASE_URL |
| Site info | `.env` | SITE_NAME, SITE_URL |
| Database | `core/settings.py` | SQLite (dev), will be Postgres (prod) |

---

## Extension Points

| Feature | Where to Add |
|---------|-------------|
| New topic kind (e.g., RAG) | `agents/service.py` → add routing branch |
| New agent type | `agents/` → new agent file, wire in `service.py` |
| New database type | `agents/db_connector.py` → add elif branch |
| New view/page | `apps/web/views/` + `urls.py` + `templates/` |
| New model | `apps/db/models.py` → makemigrations → migrate |
| Admin customization | `apps/db/admin.py` |
