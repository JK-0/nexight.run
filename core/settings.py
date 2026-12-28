# Workflow: docs/01-project-structure.md
# Workflow: docs/07-application-workflow.md → "Configuration Dependencies"
import os
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-insecure-key')
DEBUG = os.environ.get('DEBUG', 'True') == 'True'
ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', '*').split(',')

# Production hardening — behind ACA (or any HTTPS reverse proxy).
# Docs: docs/08-azure-deployment.md
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if o]
if not DEBUG:
    # ACA terminates TLS at the ingress and forwards X-Forwarded-Proto.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# Error reporting — Sentry (centralizes runtime errors across projects in one
# dashboard). Off unless SENTRY_DSN is set, so dev makes no outbound calls.
# DjangoIntegration auto-enables via sentry-sdk[django]. PII and local-variable
# capture are disabled so customer business data / SQL / questions never leave.
SENTRY_DSN = os.environ.get('SENTRY_DSN', '')
if SENTRY_DSN:
    import sentry_sdk
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=os.environ.get('SENTRY_ENVIRONMENT', 'development' if DEBUG else 'production'),
        release=os.environ.get('SENTRY_RELEASE') or None,
        traces_sample_rate=0.0,         # errors only — no perf overhead/quota
        send_default_pii=False,         # don't ship user/IP data
        include_local_variables=False,  # don't ship business data / SQL / questions in stack frames
    )

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'storages',
    'apps.db',
    'apps.web',
    'apps.agents',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.site_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'

DATABASE_URL = os.environ.get('DATABASE_URL', '')
if DATABASE_URL:
    _db = urlparse(DATABASE_URL)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': _db.path.lstrip('/'),
            'USER': _db.username,
            'PASSWORD': _db.password,
            'HOST': _db.hostname,
            'PORT': _db.port or 5432,
            # Ping a pooled connection before reuse and reconnect if the server
            # (Neon) dropped it while idle — avoids "SSL connection has been
            # closed unexpectedly" on the first query of a request.
            'CONN_HEALTH_CHECKS': True,
            'OPTIONS': {
                'sslmode': 'require',
            },
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.environ.get('DATABASE_PATH', BASE_DIR / 'db.sqlite3'),
        }
    }

# Docs: docs/02-authentication-workflow.md → "Email Backend" section
AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'apps.db.backends.EmailBackend',
]

# Docs: docs/02-authentication-workflow.md → "Email Configuration" section
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = 'smtp.resend.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = 'resend'
EMAIL_HOST_PASSWORD = os.environ.get('RESEND_API_KEY', '')

DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'Nexight <noreply@nexight.run>')
# Where the public contact form delivers.
SUPPORT_EMAIL = os.environ.get('SUPPORT_EMAIL', 'support@nexight.run')

# Static — root-relative so {% static %} URLs resolve on nested routes
# (e.g. /topics/5/) and as absolute og:image / favicon links.
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    'default': {
        'BACKEND': 'storages.backends.s3boto3.S3Boto3Storage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Backblaze B2 (S3-compatible) for media
AWS_ACCESS_KEY_ID = os.environ.get('B2_KEY_ID', '')
AWS_SECRET_ACCESS_KEY = os.environ.get('B2_APPLICATION_KEY', '')
AWS_STORAGE_BUCKET_NAME = os.environ.get('B2_BUCKET_NAME', 'nexight-run')
AWS_S3_ENDPOINT_URL = os.environ.get('B2_ENDPOINT', 'https://s3.us-east-005.backblazeb2.com')
AWS_S3_REGION_NAME = 'us-east-005'
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = True

# Site
SITE_URL = os.environ.get('SITE_URL', 'http://localhost:8000')
SITE_NAME = os.environ.get('SITE_NAME', 'Nexight')
# Default meta description / OG copy for pages that don't set their own.
SITE_DESCRIPTION = os.environ.get(
    'SITE_DESCRIPTION',
    'Nexight is a data analytics platform with AI agents. Query your databases '
    'in plain English, search your documents with cited answers, and connect '
    'tools like Jira, CloudWatch, and Tableau — no SQL required.',
)

# Analytics — GA4 Measurement ID (Google Analytics → Admin → Data Streams → Web).
# Blank disables analytics; when set, the gtag script loads only after the
# visitor accepts the cookie banner (templates/web/includes/cookie_consent.html).
GA_MEASUREMENT_ID = os.environ.get('GA_MEASUREMENT_ID', '')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = '/login/'

# LLM (chat) — routed through OpenRouter's OpenAI-compatible API so any
# provider's model (OpenAI / Anthropic / Google / Meta / …) works with one key.
# LLM_MODEL holds an OpenRouter ID; the curated picker lives in
# apps/agents/model_catalog.py. Per-topic overrides come from Topic.llm_model.
LLM_MODEL = os.environ.get('LLM_MODEL', 'openai/gpt-4o-mini')
LLM_API_KEY = os.environ.get('LLM_API_KEY', '')
LLM_BASE_URL = os.environ.get('LLM_BASE_URL', 'https://openrouter.ai/api/v1')

# RAG / Vector Store. Embeddings use their own key/endpoint (OpenAI direct):
# OpenRouter has no embeddings endpoint and the embedding model must stay fixed
# per collection, so it's deliberately separate from the chat LLM above.
QDRANT_URL = os.environ.get('QDRANT_URL', 'http://localhost:6333')
QDRANT_API_KEY = os.environ.get('QDRANT_API_KEY', None)
EMBEDDING_MODEL = os.environ.get('EMBEDDING_MODEL', 'text-embedding-3-small')
EMBEDDING_API_KEY = os.environ.get('EMBEDDING_API_KEY', '') or LLM_API_KEY
EMBEDDING_BASE_URL = os.environ.get('EMBEDDING_BASE_URL', None)

# MCP Server
MCP_SERVER_URL = os.environ.get('MCP_SERVER_URL', 'http://mcp:8080')
MCP_APPS = os.environ.get('MCP_APPS', 'snowflake,jira,cloudwatch,tableau')

# Logging — stream to stdout so ACA / `az containerapp logs` captures it.
# Docs: docs/08-azure-deployment.md
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {'format': '{levelname} {asctime} {name} {message}', 'style': '{'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
    },
    'root': {'handlers': ['console'], 'level': 'INFO'},
    'loggers': {
        'apps': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
        'django': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
    },
}

