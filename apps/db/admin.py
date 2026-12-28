# Workflow: docs/04-django-admin.md
import json
from django import forms
from django.contrib import admin, messages
from django.utils.html import format_html
from .models import OTPToken, Connection, Topic, Document, Chat, ChatThread, ChatMessage, MCPAPIKey


def pretty_json(data):
    """Render a JSON field as formatted, syntax-highlighted HTML."""
    if not data:
        return "-"
    try:
        formatted = json.dumps(data, indent=2, default=str, ensure_ascii=False)
    except (TypeError, ValueError):
        formatted = str(data)
    return format_html('<pre style="max-height:400px;overflow:auto;background:#f8f9fa;padding:12px;border-radius:6px;font-size:12px;line-height:1.4">{}</pre>', formatted)


@admin.register(OTPToken)
class OTPTokenAdmin(admin.ModelAdmin):
    list_display = ('user', 'token', 'created_at', 'is_used', 'is_expired')
    list_filter = ('is_used',)
    readonly_fields = ('token', 'created_at', 'expires_at')

    @admin.display(boolean=True, description='Expired')
    def is_expired(self, obj):
        return not obj.is_valid()


@admin.register(Connection)
class ConnectionAdmin(admin.ModelAdmin):
    list_display = ('name', 'connection_type', 'owner', 'is_active', 'created_at')
    list_filter = ('connection_type', 'is_active')
    search_fields = ('name',)
    readonly_fields = ('config_formatted',)

    @admin.display(description='Config (formatted)')
    def config_formatted(self, obj):
        return pretty_json(obj.config)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from apps.agents.db_connector import introspect_schema
        try:
            schema = introspect_schema(obj)
            obj.config['schema_metadata'] = schema
            obj.save(update_fields=['config'])
            table_count = len(schema)
            messages.success(request, f"Schema introspected: {table_count} table(s) found.")
        except Exception as e:
            messages.warning(request, f"Schema introspection failed: {e}")


class DocumentInline(admin.TabularInline):
    model = Document
    extra = 1
    readonly_fields = ('status', 'chunk_count', 'indexed_at', 'error_message')


class TopicForm(forms.ModelForm):
    selected_tables = forms.MultipleChoiceField(
        choices=[],
        widget=admin.widgets.FilteredSelectMultiple("tables", is_stacked=False),
        required=False,
        help_text="Select which tables this topic can query. Leave empty to use all tables.",
    )

    class Meta:
        model = Topic
        fields = '__all__'

    class Media:
        css = {'all': ('admin/css/widgets.css',)}
        js = ('admin/js/core.js', 'admin/js/SelectFilter2.js')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        connection = None
        if self.instance and self.instance.pk:
            connection = self.instance.connection
        if not connection and self.data.get('connection'):
            try:
                connection = Connection.objects.get(pk=self.data['connection'])
            except Connection.DoesNotExist:
                pass
        if connection:
            schema = connection.config.get('schema_metadata', {})
            choices = sorted((t, t) for t in schema.keys())
            self.fields['selected_tables'].choices = choices
        if self.instance and self.instance.pk and self.instance.selected_tables:
            self.initial['selected_tables'] = self.instance.selected_tables


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    form = TopicForm
    list_display = ('name', 'kind', 'status', 'connection', 'table_count', 'created_by', 'created_at')
    list_filter = ('kind', 'status')
    search_fields = ('name', 'description')
    readonly_fields = ('created_at', 'updated_at', 'context_metadata_formatted')
    inlines = [DocumentInline]

    @admin.display(description='Tables')
    def table_count(self, obj):
        if obj.selected_tables:
            return len(obj.selected_tables)
        return '-'

    @admin.display(description='Context Metadata (formatted)')
    def context_metadata_formatted(self, obj):
        return pretty_json(obj.context_metadata)

    def save_model(self, request, obj, form, change):
        obj.selected_tables = form.cleaned_data.get('selected_tables', [])
        super().save_model(request, obj, form, change)
        if obj.kind == 'structured' and obj.connection:
            full_schema = obj.connection.config.get('schema_metadata', {})
            if obj.selected_tables:
                filtered = {t: cols for t, cols in full_schema.items() if t in obj.selected_tables}
            else:
                filtered = full_schema
            obj.context_metadata = {'schema_metadata': filtered}
            obj.save(update_fields=['context_metadata'])
            messages.success(request, f"Context metadata updated with {len(filtered)} table(s).")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ('filename', 'topic', 'status', 'chunk_count', 'created_at', 'indexed_at')
    list_filter = ('status', 'topic')
    readonly_fields = ('filename', 'status', 'chunk_count', 'error_message', 'created_at', 'indexed_at')
    actions = ['index_documents']

    @admin.action(description="Index selected documents into Qdrant")
    def index_documents(self, request, queryset):
        from apps.agents.vector_store import index_document
        success = 0
        failed = 0
        for doc in queryset:
            try:
                index_document(doc)
                if doc.status == 'indexed':
                    success += 1
                else:
                    failed += 1
            except Exception as e:
                doc.status = 'failed'
                doc.error_message = str(e)
                doc.save()
                failed += 1
        messages.success(request, f"Indexed {success} document(s). {failed} failed.")


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    fields = ('role', 'content', 'metadata_preview', 'created_at')
    readonly_fields = ('role', 'content', 'metadata_preview', 'created_at')
    ordering = ('created_at',)

    @admin.display(description='Metadata')
    def metadata_preview(self, obj):
        if not obj.metadata:
            return "-"
        keys = list(obj.metadata.keys())
        return format_html('<span style="font-size:11px;color:#666">{}</span>', ", ".join(keys))


class ChatThreadInline(admin.TabularInline):
    model = ChatThread
    extra = 0
    readonly_fields = ('title', 'is_active', 'created_at', 'last_activity')
    show_change_link = True


@admin.register(Chat)
class ChatAdmin(admin.ModelAdmin):
    list_display = ('user', 'topic', 'created_at', 'thread_count')
    list_filter = ('topic',)
    readonly_fields = ('created_at', 'updated_at')
    inlines = [ChatThreadInline]

    @admin.display(description='Threads')
    def thread_count(self, obj):
        return obj.threads.count()


@admin.register(ChatThread)
class ChatThreadAdmin(admin.ModelAdmin):
    list_display = ('title', 'chat', 'is_active', 'message_count', 'last_activity')
    list_filter = ('is_active', 'chat__topic')
    readonly_fields = ('created_at', 'last_activity')
    inlines = [ChatMessageInline]

    @admin.display(description='Messages')
    def message_count(self, obj):
        return obj.messages.count()


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ('short_content', 'role', 'thread', 'created_at')
    list_filter = ('role', 'thread__chat__topic')
    readonly_fields = ('thread', 'role', 'content', 'metadata_formatted', 'created_at')

    @admin.display(description='Content')
    def short_content(self, obj):
        return obj.content[:80]

    @admin.display(description='Metadata (formatted)')
    def metadata_formatted(self, obj):
        return pretty_json(obj.metadata)


@admin.register(MCPAPIKey)
class MCPAPIKeyAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'is_active', 'scopes', 'is_internal', 'created_at', 'last_used_at')
    list_filter = ('is_active', 'is_internal')
    search_fields = ('name', 'key')
    readonly_fields = ('key', 'created_at', 'last_used_at')
    actions = ['revoke_keys']

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields
        return ('created_at', 'last_used_at')

    @admin.action(description="Revoke selected API keys")
    def revoke_keys(self, request, queryset):
        count = queryset.update(is_active=False)
        messages.success(request, f"Revoked {count} API key(s).")


admin.site.site_header = "Nexight Admin"
admin.site.site_title = "Nexight"
admin.site.index_title = "Product Administration"
