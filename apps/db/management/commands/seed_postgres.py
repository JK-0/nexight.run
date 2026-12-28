"""Create a PostgreSQL connection + structured topic for Neon."""
from urllib.parse import unquote, urlparse

from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model

from apps.db.models import Connection, Topic
from apps.agents.db_connector import introspect_schema

User = get_user_model()


class Command(BaseCommand):
    help = "Create Neon PostgreSQL connection and structured topic"

    def add_arguments(self, parser):
        parser.add_argument('url', help="postgresql://user:password@host:5432/database (use a read-only account)")

    def handle(self, *args, **options):
        url = urlparse(options['url'])
        if not (url.scheme.startswith('postgres') and url.hostname and url.username and url.path.strip('/')):
            raise CommandError("Expected postgresql://user:password@host:5432/database")
        config = {
            'user': unquote(url.username),
            'password': unquote(url.password or ''),
            'host': url.hostname,
            'port': url.port or 5432,
            'database': url.path.strip('/'),
            'sslmode': 'require',
        }

        user = User.objects.first()
        if not user:
            raise CommandError("No users yet. Run `python manage.py createsuperuser` first.")

        conn, created = Connection.objects.get_or_create(
            name='Neon PostgreSQL',
            defaults={
                'connection_type': 'postgres',
                'config': config,
                'owner': user,
            }
        )
        self.stdout.write(f"Connection: {conn.name} (new={created})")

        self.stdout.write("Introspecting schema...")
        try:
            schema = introspect_schema(conn)
            conn.config['schema_metadata'] = schema
            conn.save()
            self.stdout.write(self.style.SUCCESS(f"Found {len(schema)} table(s):"))
            for table, cols in schema.items():
                col_names = ", ".join(c['name'] for c in cols[:6])
                suffix = "..." if len(cols) > 6 else ""
                self.stdout.write(f"  {table}: {col_names}{suffix}")
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Schema introspection failed: {e}"))

        topic, t_created = Topic.objects.get_or_create(
            name='Neon Database',
            defaults={
                'description': 'PostgreSQL database on Neon (neondb)',
                'kind': 'structured',
                'status': 'active',
                'connection': conn,
                'created_by': user,
            }
        )
        self.stdout.write(self.style.SUCCESS(f"Topic: {topic.name} (new={t_created})"))
        self.stdout.write("\nDone! Go to /dashboard/ and select 'Neon Database' topic.")
