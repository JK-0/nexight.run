# Workflow: docs/02-authentication-workflow.md → "Models" (OTPToken)
# Workflow: docs/06-chat-workflow.md → "Data Models" (Connection, Topic, Chat, ChatThread, ChatMessage)
import secrets
from datetime import timedelta

from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

from apps.agents.connectors import CONNECTION_TYPE_CHOICES


class OTPToken(models.Model):
    MAX_ATTEMPTS = 5     # wrong guesses before a code stops working
    MAX_PER_HOUR = 10    # codes per user per hour

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='otp_tokens')
    token = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    # db_default: the previous version keeps inserting rows during a rollout.
    attempts = models.PositiveSmallIntegerField(default=0, db_default=0)

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = f"{secrets.randbelow(1_000_000):06d}"
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(minutes=10)
        super().save(*args, **kwargs)

    def is_valid(self):
        return (not self.is_used and self.attempts < self.MAX_ATTEMPTS
                and timezone.now() < self.expires_at)

    @classmethod
    def limit_reached(cls, user):
        """Too many codes requested for this user in the last hour."""
        since = timezone.now() - timedelta(hours=1)
        return cls.objects.filter(user=user, created_at__gte=since).count() >= cls.MAX_PER_HOUR

    @classmethod
    def verify(cls, user, token):
        """Check *token* against the user's latest code, and use it up if correct.

        Attempts are counted in the database, per code, before comparing. The
        limit therefore holds across IP addresses, processes and restarts.
        """
        otp = cls.objects.filter(user=user, is_used=False).order_by('-created_at').first()
        if not otp:
            return False
        live = cls.objects.filter(pk=otp.pk, is_used=False, expires_at__gt=timezone.now())
        if not live.filter(attempts__lt=cls.MAX_ATTEMPTS).update(attempts=models.F('attempts') + 1):
            return False
        if not secrets.compare_digest(otp.token.encode(), token.encode()):
            return False
        return bool(live.update(is_used=True))

    def __str__(self):
        status = 'valid' if self.is_valid() else 'expired'
        return f"OTP for {self.user.email} ({status})"


class Connection(models.Model):
    # Choices (and per-type credential fields) live in apps.agents.connectors so
    # the model, the form, and the MCP credential mapping stay in sync.
    CONNECTION_TYPES = CONNECTION_TYPE_CHOICES
    name = models.CharField(max_length=200)
    connection_type = models.CharField(max_length=20, choices=CONNECTION_TYPES)
    config = models.JSONField(default=dict, help_text="host, port, database, schema, etc.")
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='connections')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.connection_type})"


class Topic(models.Model):
    KIND_CHOICES = [
        ('structured', 'Structured (SQL)'),
        ('unstructured', 'Unstructured (RAG)'),
        ('mcp', 'MCP (Tools)'),
    ]
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('processing', 'Processing'),
    ]
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='structured')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    connection = models.ForeignKey(Connection, on_delete=models.SET_NULL, null=True, blank=True)
    selected_tables = models.JSONField(default=list, blank=True, help_text="Tables from the connection to expose to the agent")
    llm_model = models.CharField(max_length=100, blank=True, help_text="OpenRouter model ID for this topic's chat (blank = server default). Choices in apps/agents/model_catalog.py")
    business_context = models.TextField(blank=True, help_text="Describe column meanings, table relationships, and business logic for the AI agent")
    context_metadata = models.JSONField(default=dict, blank=True, help_text="Business context for AI")
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='topics')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class Chat(models.Model):
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('topic', 'user')

    def __str__(self):
        return f"{self.user.email} → {self.topic.name}"


class ChatThread(models.Model):
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name='threads')
    title = models.CharField(max_length=200, default='New conversation')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} ({self.chat})"


class ChatMessage(models.Model):
    ROLE_CHOICES = [
        ('user', 'User'),
        ('assistant', 'Assistant'),
    ]
    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.role}: {self.content[:50]}"


class Document(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('indexed', 'Indexed'),
        ('failed', 'Failed'),
    ]
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField(upload_to='documents/')
    filename = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    chunk_count = models.IntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    indexed_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.filename and self.file:
            self.filename = self.file.name.split('/')[-1]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.filename} ({self.status})"


class MCPAPIKey(models.Model):
    key = models.CharField(max_length=64, unique=True, db_index=True)
    name = models.CharField(max_length=200, help_text="Descriptive name for this key")
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='mcp_api_keys')
    is_active = models.BooleanField(default=True)
    scopes = models.JSONField(default=list, help_text="Allowed MCP apps: snowflake, jira, cloudwatch, tableau, azuresql, bigquery, cosmosdb, mongodb, dynamodb, firestore, realtimedb, postgres, mysql, qdrant")
    is_internal = models.BooleanField(default=False, help_text="System key for internal agent use")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.key:
            self.key = f"nxi_{secrets.token_urlsafe(36)}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({'active' if self.is_active else 'revoked'})"
