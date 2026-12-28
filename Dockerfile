FROM python:3.12-slim AS builder

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --frozen

FROM python:3.12-slim

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

COPY . .

# Build the WhiteNoise manifest (staticfiles/staticfiles.json). Required because
# settings use CompressedManifestStaticFilesStorage; without it, DEBUG=False 500s.
# Runs with build-time defaults (no .env in image) — collectstatic needs no DB/secrets.
RUN python manage.py collectstatic --noinput

EXPOSE 8000 8080

# One image, roles selected by RUN_MODE (avoids fragile ACA --command/--args):
#   RUN_MODE=mcp    -> MCP server (runmcp on :8080)
#   RUN_MODE=report -> daily usage report (dailyreport, run-to-completion job)
#   else            -> gunicorn web (:$PORT)
# NOTE: WEB_CONCURRENCY is intentionally NOT in ENV — uvicorn (MCP mode) reads it
# as its worker count and crashes with a non-importable app object. gunicorn
# defaults it inline below.
#
# gunicorn web also emits a parseable access line per request to stdout
# (--access-logformat 'ACCESSLOG ...'). It lands in Log Analytics
# (ContainerAppConsoleLogs_CL) where `manage.py dailyreport` parses it for the
# top-paths / top-user-agents traffic audit — ACA has no Cloud-Run-style
# per-request logs, so the app supplies them. %(U)s is the path sans query.
ENV PORT=8000
CMD ["sh", "-c", "if [ \"$RUN_MODE\" = mcp ]; then exec python manage.py runmcp --host 0.0.0.0 --port 8080; elif [ \"$RUN_MODE\" = report ]; then exec python manage.py dailyreport; else exec gunicorn core.wsgi:application --bind 0.0.0.0:${PORT} --workers ${WEB_CONCURRENCY:-3} --access-logfile - --access-logformat 'ACCESSLOG status=%(s)s method=%(m)s path=%(U)s ua=\"%(a)s\"'; fi"]
