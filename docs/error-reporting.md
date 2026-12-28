# Error Reporting (Sentry)

Centralized runtime error reporting for all our projects in **one Sentry
dashboard** — free tier. Each app is a separate Sentry "project" under one org;
errors from all of them show up in the same place, filterable by project and
environment.

## One-time account setup (do once)

1. Create a free org at <https://sentry.io>.
2. For **each** app, create a Sentry project (platform: **Django**).
   Each project gives you a **DSN** (`https://<key>@<org>.ingest.sentry.io/<id>`).
3. (Optional) Add alert rules per project → email/Slack on new issues.

Free tier (verify current limits on sentry.io): ~5k errors/month, 1 user,
~30-day retention, unlimited projects.

## Wiring it into a Django project

This repo is already wired (see below). For **each other Django project**, repeat
these three steps — that's the whole recipe:

1. **Add the dependency**

   ```toml
   # pyproject.toml  (or: pip install "sentry-sdk[django]")
   "sentry-sdk[django]>=2.0",
   ```

2. **Initialize in settings** (early, after `load_dotenv()` / once `DEBUG` is known):

   ```python
   SENTRY_DSN = os.environ.get('SENTRY_DSN', '')
   if SENTRY_DSN:
       import sentry_sdk
       sentry_sdk.init(
           dsn=SENTRY_DSN,
           environment=os.environ.get('SENTRY_ENVIRONMENT', 'development' if DEBUG else 'production'),
           release=os.environ.get('SENTRY_RELEASE') or None,
           traces_sample_rate=0.0,         # errors only
           send_default_pii=False,         # don't ship user/IP data
           include_local_variables=False,  # don't ship request/DB data in stack frames
       )
   ```

   `DjangoIntegration` auto-enables with `sentry-sdk[django]`; unhandled
   exceptions in views/middleware are captured automatically. With no DSN set,
   init is skipped — no overhead, no network calls (good for local dev).

3. **Set the env var** for that project's DSN (each project has its own):

   ```
   SENTRY_DSN=https://...ingest.sentry.io/...
   SENTRY_ENVIRONMENT=production
   ```

That's it. Use a **distinct DSN per project** so they appear as separate projects
in the one dashboard.

## Reporting errors that are caught (not just crashes)

Sentry auto-captures *unhandled* exceptions. If your code catches an exception and
returns a friendly message instead (so it never propagates), report it explicitly:

```python
import sentry_sdk
sentry_sdk.capture_exception(e)   # no-op if Sentry isn't configured
```

## What's wired in this repo (nexight)

- Dependency: `sentry-sdk[django]` in `pyproject.toml`.
- Init: `core/settings.py` (guarded by `SENTRY_DSN`).
- Caught LLM/agent failures are also reported via `sentry_sdk.capture_exception`
  in `apps/agents/service.py` (`query_topic`) and `apps/agents/mcp_agent.py`
  (`invoke`) — so a rate-limited/bad model shows the user a friendly message **and**
  lands in Sentry.
- Env: `SENTRY_DSN` and `SENTRY_ENVIRONMENT`. Set them in `.env` locally. In
  production, the deploy pipeline passes the `SENTRY_DSN` GitHub secret.

## Verifying

```bash
# With SENTRY_DSN set in .env:
docker compose up -d --build
# Trigger a test event:
docker compose exec web python -c "import sentry_sdk, django; django.setup(); sentry_sdk.capture_message('sentry test from nexight')"
```

The event should appear in the project's Issues within a few seconds. Or chat with
a deliberately bad/rate-limited model and confirm the exception shows up there too.
