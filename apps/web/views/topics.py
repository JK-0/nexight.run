# User-facing topic creation + management (private per creator).
# Workflow: docs/06-chat-workflow.md → "Data Models" (Topic, Document)
# Workflow: docs/09-database-mcp-connectors.md → "Per-topic (multi-tenant)"
from django.conf import settings
from django.contrib import messages
from django.shortcuts import render, redirect, get_object_or_404

from apps.db.models import Topic, Connection, Document
from apps.agents.connectors import (
    topic_credentials, type_label, SQL_TYPES, CONNECTION_TYPE_CHOICES,
)
from apps.agents.model_catalog import MODEL_CATALOG, is_allowed
from apps.web.decorators import login_required_web
from apps.web.forms import TopicForm


@login_required_web
def topic_create(request):
    if request.method == 'POST':
        form = TopicForm(request.POST, user=request.user)
        if form.is_valid():
            cd = form.cleaned_data
            kind = cd['kind']
            topic = Topic(
                name=cd['name'],
                description=cd.get('description', ''),
                kind=kind,
                status='active',
                created_by=request.user,
                business_context=cd.get('business_context', ''),
            )

            if kind == 'structured':
                conn = cd['connection']
                topic.connection = conn
                # Tables come from HTMX-loaded checkboxes; empty = all tables.
                selected = request.POST.getlist('selected_tables')
                topic.selected_tables = selected
                topic.save()
                full_schema = conn.config.get('schema_metadata', {})
                filtered = ({t: c for t, c in full_schema.items() if t in selected}
                            if selected else full_schema)
                topic.context_metadata = {'schema_metadata': filtered}
                topic.save(update_fields=['context_metadata'])

            elif kind == 'mcp':
                app = cd['mcp_app']
                conn = cd['mcp_connection']
                topic.context_metadata = {
                    'mcp_config': {
                        'mcp_server_url': cd.get('mcp_server_url') or settings.MCP_SERVER_URL,
                        'enabled_apps': [app],
                        # Credentials pulled from the chosen connection and mapped
                        # to this app's MCP tool argument names.
                        'credentials': {app: topic_credentials(conn)},
                    }
                }
                topic.save()

            else:  # unstructured (RAG): create, then send them to upload docs
                topic.save()
                messages.success(request, f"Topic '{topic.name}' created — now add documents.")
                return redirect('topic_detail', pk=topic.pk)

            messages.success(request, f"Topic '{topic.name}' created.")
            return redirect('dashboard')
    else:
        form = TopicForm(user=request.user, initial={
            'kind': 'structured',
            'mcp_server_url': settings.MCP_SERVER_URL,
        })
    return render(request, 'web/topics/form.html', {'form': form})


@login_required_web
def topic_tables(request):
    """HTMX GET: render table checkboxes for the chosen (owned) connection.
    `selected` (comma-separated) pre-checks tables — used when editing a topic."""
    conn_id = request.GET.get('connection')
    selected = {t for t in (request.GET.get('selected') or '').split(',') if t}
    tables = []
    if conn_id:
        try:
            conn = Connection.objects.get(pk=conn_id, owner=request.user)
            tables = sorted(conn.config.get('schema_metadata', {}).keys())
        except (Connection.DoesNotExist, ValueError, TypeError):
            pass
    return render(request, 'web/topics/_tables.html', {
        'tables': tables, 'selected_tables': selected})


@login_required_web
def topic_connections(request):
    """HTMX GET: for the chosen MCP app, render the matching connection dropdown
    and pre-fill the MCP server URL."""
    from django.conf import settings
    app = request.GET.get('mcp_app', '')
    connections = []
    if app:
        connections = Connection.objects.filter(
            owner=request.user, connection_type=app, is_active=True).order_by('name')
    return render(request, 'web/topics/_connections.html', {
        'app': app,
        'app_label': type_label(app) if app else '',
        'connections': connections,
        # `server_url`/`selected` carry the topic's current values when editing.
        'default_server_url': request.GET.get('server_url') or settings.MCP_SERVER_URL,
        'selected_conn': request.GET.get('selected', ''),
    })


@login_required_web
def topic_detail(request, pk):
    topic = get_object_or_404(Topic, pk=pk, created_by=request.user)
    ctx = {
        'topic': topic,
        'documents': topic.documents.order_by('-created_at'),
        'model_catalog': MODEL_CATALOG,
    }
    if topic.kind == 'structured':
        ctx['sql_connections'] = Connection.objects.filter(
            owner=request.user, is_active=True,
            connection_type__in=SQL_TYPES).order_by('name')
        ctx['selected_tables_csv'] = ",".join(topic.selected_tables or [])
    elif topic.kind == 'mcp':
        mcp_cfg = (topic.context_metadata or {}).get('mcp_config', {})
        ctx['current_app'] = (mcp_cfg.get('enabled_apps') or [''])[0]
        ctx['current_server_url'] = mcp_cfg.get('mcp_server_url') or settings.MCP_SERVER_URL
        ctx['app_choices'] = CONNECTION_TYPE_CHOICES
    return render(request, 'web/topics/detail.html', ctx)


@login_required_web
def topic_connection_update(request, pk):
    """Change a structured topic's connection + tables, or an MCP topic's app +
    connection. Re-derives context_metadata the same way topic_create does."""
    topic = get_object_or_404(Topic, pk=pk, created_by=request.user)
    if request.method != 'POST':
        return redirect('topic_detail', pk=pk)

    if topic.kind == 'structured':
        try:
            conn = Connection.objects.get(
                pk=request.POST.get('connection'), owner=request.user,
                connection_type__in=SQL_TYPES)
        except (Connection.DoesNotExist, ValueError, TypeError):
            messages.warning(request, 'Pick a valid SQL connection.')
            return redirect('topic_detail', pk=pk)
        selected = request.POST.getlist('selected_tables')
        topic.connection = conn
        topic.selected_tables = selected
        full_schema = conn.config.get('schema_metadata', {})
        filtered = ({t: c for t, c in full_schema.items() if t in selected}
                    if selected else full_schema)
        topic.context_metadata = {'schema_metadata': filtered}
        topic.save()
        messages.success(request, 'Connection updated.')

    elif topic.kind == 'mcp':
        app = request.POST.get('mcp_app')
        try:
            conn = Connection.objects.get(
                pk=request.POST.get('mcp_connection'), owner=request.user)
        except (Connection.DoesNotExist, ValueError, TypeError):
            messages.warning(request, 'Pick a connection for this app.')
            return redirect('topic_detail', pk=pk)
        if conn.connection_type != app:
            messages.warning(request, f'That connection is not a "{type_label(app)}" connection.')
            return redirect('topic_detail', pk=pk)
        topic.connection = conn  # persist so future edits can pre-select it
        topic.context_metadata = {
            'mcp_config': {
                'mcp_server_url': request.POST.get('mcp_server_url') or settings.MCP_SERVER_URL,
                'enabled_apps': [app],
                'credentials': {app: topic_credentials(conn)},
            }
        }
        topic.save()
        messages.success(request, 'Connection updated.')

    return redirect('topic_detail', pk=pk)


@login_required_web
def topic_update(request, pk):
    """Edit a topic's name, description, and business context after creation.
    Business context is read live by every agent (SQL/RAG/MCP), so edits take
    effect on the next question — no re-indexing or reconnect needed."""
    topic = get_object_or_404(Topic, pk=pk, created_by=request.user)
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        if name:
            topic.name = name
        topic.description = request.POST.get('description', topic.description)
        topic.business_context = request.POST.get('business_context', topic.business_context)
        model = (request.POST.get('llm_model') or '').strip()
        # Blank = "use server default"; anything else must be in the catalog.
        if model == '' or is_allowed(model):
            topic.llm_model = model
        topic.save()
        messages.success(request, f"Topic '{topic.name}' updated.")
    return redirect('topic_detail', pk=pk)


@login_required_web
def document_upload(request, pk):
    topic = get_object_or_404(Topic, pk=pk, created_by=request.user, kind='unstructured')
    if request.method == 'POST' and request.FILES.get('file'):
        doc = Document.objects.create(topic=topic, file=request.FILES['file'])
        from apps.agents.vector_store import index_document
        try:
            index_document(doc)
            if doc.status == 'indexed':
                messages.success(request, f"Indexed {doc.filename} ({doc.chunk_count} chunks).")
            else:
                messages.warning(request, f"{doc.filename}: {doc.error_message or 'indexing failed'}.")
        except Exception as exc:
            doc.status = 'failed'
            doc.error_message = str(exc)
            doc.save()
            messages.warning(request, f"Saved {doc.filename}, but indexing failed: {exc}")
    return redirect('topic_detail', pk=pk)


@login_required_web
def document_replace(request, pk, doc_id):
    """Re-index an existing document, optionally swapping in a new file.

    POST with a ``file`` → replace the file and re-index.
    POST without a file → re-index the current file (e.g. after a failure).
    Old chunks are dropped from Qdrant first so stale content can't be retrieved.
    """
    topic = get_object_or_404(Topic, pk=pk, created_by=request.user, kind='unstructured')
    doc = get_object_or_404(Document, pk=doc_id, topic=topic)
    if request.method == 'POST':
        from apps.agents.vector_store import delete_document, index_document
        try:
            delete_document(doc)
        except Exception:
            pass  # best-effort; re-indexing below re-establishes the chunks
        new_file = request.FILES.get('file')
        if new_file:
            doc.file.delete(save=False)  # drop the old file from media storage
            doc.file = new_file
            doc.filename = ''  # save() recomputes from the new file
        doc.status = 'pending'
        doc.chunk_count = 0
        doc.error_message = ''
        doc.indexed_at = None
        doc.save()
        verb = 'Replaced' if new_file else 'Re-indexed'
        try:
            index_document(doc)
            if doc.status == 'indexed':
                messages.success(request, f"{verb} {doc.filename} ({doc.chunk_count} chunks).")
            else:
                messages.warning(request, f"{doc.filename}: {doc.error_message or 'indexing failed'}.")
        except Exception as exc:
            doc.status = 'failed'
            doc.error_message = str(exc)
            doc.save()
            messages.warning(request, f"{doc.filename}: indexing failed: {exc}")
    return redirect('topic_detail', pk=pk)


@login_required_web
def topic_delete(request, pk):
    topic = get_object_or_404(Topic, pk=pk, created_by=request.user)
    if request.method == 'POST':
        name = topic.name
        if topic.kind == 'unstructured':
            from apps.agents.vector_store import delete_collection
            try:
                delete_collection(topic)
            except Exception:
                pass  # best-effort cleanup of the Qdrant collection
        topic.delete()
        messages.success(request, f"Topic '{name}' deleted.")
    return redirect('dashboard')
