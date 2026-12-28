# 01 — Project Structure

## Overview

Nexight is a monolithic Django application using Django templates + Tailwind CSS (CDN) + Alpine.js for the frontend.

## Directory Layout

```
Nexight/
├── manage.py                   # Django CLI entry point
├── pyproject.toml              # uv package config
├── .env                        # Local settings (git-ignored; copy .env.example)
├── db.sqlite3                  # Local SQLite database (git-ignored)
├── core/                       # Django project configuration
│   ├── settings.py             # Main settings (DB, apps, middleware, email)
│   ├── urls.py                 # Root URL dispatcher
│   ├── context_processors.py   # Global template context (site_name, site_url)
│   ├── wsgi.py                 # WSGI entry point
│   └── asgi.py                 # ASGI entry point
├── apps/
│   ├── db/                     # Core models & auth backend
│   │   ├── models.py           # OTPToken
│   │   ├── backends.py         # EmailBackend (authenticate by email)
│   │   ├── admin.py            # Django Admin registrations
│   │   └── apps.py             # App config
│   └── web/                    # All user-facing views & templates
│       ├── views/
│       │   ├── auth.py         # OTP login/verify/logout
│       │   ├── dashboard.py    # User dashboard
│       │   └── public.py       # Landing page
│       ├── forms.py            # EmailForm, OTPForm
│       ├── decorators.py       # @login_required_web
│       ├── urls.py             # URL routing
│       └── templatetags/
│           └── web_tags.py     # Custom filters (status_badge_class)
├── templates/web/              # Django templates
│   ├── base.html               # Authenticated layout (Tailwind + Alpine)
│   ├── base_auth.html          # Minimal centered layout (login)
│   ├── dashboard.html          # User home
│   ├── auth/login.html         # 2-step OTP login
│   ├── public/landing.html     # Marketing landing page
│   └── includes/               # Reusable partials
│       ├── header.html         # Sticky dark nav (Alpine.js dropdown)
│       ├── footer.html         # Footer
│       └── messages.html       # Toast notifications (auto-dismiss)
├── static/                     # Static assets
└── docs/                       # This documentation
```

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| SQLite (dev) | Zero-config, single-file DB for development |
| Tailwind CDN | No build step needed, rapid prototyping |
| Alpine.js | Lightweight interactivity (dropdowns, toasts) without React/Vue |
| Django sessions | Simpler than JWT for server-rendered templates |
| Passwordless OTP | No passwords to manage, store, or leak |
| Single `apps/web/` | All UI in one app, split by views/ subdirectory |
| `apps/db/` for models | Shared models decoupled from view layer |

## Running the Project

```bash
cd Nexight
uv sync                              # Install dependencies
uv run python manage.py migrate      # Create/update database
uv run python manage.py runserver    # Start at localhost:8000
```
