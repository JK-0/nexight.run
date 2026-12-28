"""
Management command to run the Nexight MCP server.

Usage:
    python manage.py runmcp
    python manage.py runmcp --port 8080 --host 0.0.0.0
    python manage.py runmcp --apps snowflake,jira --no-auth
"""

import os

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Run the Nexight MCP server (FastAPI + FastMCP)"

    def add_arguments(self, parser):
        parser.add_argument('--host', default='0.0.0.0', help='Bind host (default: 0.0.0.0)')
        parser.add_argument('--port', type=int, default=8080, help='Bind port (default: 8080)')
        parser.add_argument(
            '--apps',
            default='snowflake,jira,cloudwatch,tableau,azuresql,bigquery,cosmosdb,mongodb,dynamodb,firestore,realtimedb,postgres,mysql,qdrant',
            help='Comma-separated MCP apps to enable',
        )
        parser.add_argument('--no-auth', action='store_true', help='Disable API key authentication')

    def handle(self, *args, **options):
        import uvicorn

        from mcpserver.auth import wrap
        from mcpserver.server import create_app

        host = options['host']
        port = options['port']
        enabled_apps = [a.strip() for a in options['apps'].split(',') if a.strip()]

        if options['no_auth']:
            os.environ['MCP_AUTH_ENABLED'] = 'false'

        self.stdout.write(f"Starting MCP server on {host}:{port}")
        self.stdout.write(f"Enabled apps: {', '.join(enabled_apps)}")
        self.stdout.write(f"Auth: {'disabled' if options['no_auth'] else 'enabled (API key)'}")

        self._ensure_internal_key(enabled_apps)

        fastapi_app = create_app(enabled_apps)
        app = wrap(fastapi_app)
        uvicorn.run(app, host=host, port=port)

    def _ensure_internal_key(self, enabled_apps):
        from django.contrib.auth import get_user_model

        from apps.db.models import MCPAPIKey

        User = get_user_model()
        admin = User.objects.filter(is_superuser=True).first()
        if not admin:
            self.stdout.write(self.style.WARNING("No superuser found; skipping internal key creation"))
            return

        key, created = MCPAPIKey.objects.get_or_create(
            name="nexight-internal-agent",
            is_internal=True,
            defaults={
                'owner': admin,
                'scopes': list(enabled_apps),
                'is_active': True,
            },
        )
        if created:
            self.stdout.write(self.style.SUCCESS(f"Created internal API key: {key.key[:16]}..."))
        else:
            # Keep scopes in sync so newly-enabled apps aren't 401'd by the auth middleware.
            if set(key.scopes or []) != set(enabled_apps):
                key.scopes = list(enabled_apps)
                key.save(update_fields=['scopes'])
                self.stdout.write(f"Updated internal API key scopes: {', '.join(enabled_apps)}")
            else:
                self.stdout.write(f"Internal API key exists: {key.key[:16]}...")
