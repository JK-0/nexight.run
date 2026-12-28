# User-facing CRUD for database Connections (private per owner).
# Workflow: docs/06-chat-workflow.md → "Data Models" (Connection)
from django.contrib import messages
from django.shortcuts import render, redirect, get_object_or_404

from apps.db.models import Connection
from apps.agents.connectors import SQL_TYPES
from apps.web.decorators import login_required_web
from apps.web.forms import ConnectionForm


@login_required_web
def connection_list(request):
    connections = Connection.objects.filter(owner=request.user).order_by('-created_at')
    return render(request, 'web/connections/list.html', {'connections': connections})


@login_required_web
def connection_create(request):
    if request.method == 'POST':
        form = ConnectionForm(request.POST)
        if form.is_valid():
            conn = Connection.objects.create(
                name=form.cleaned_data['name'],
                connection_type=form.cleaned_data['connection_type'],
                config=form.build_config(),
                owner=request.user,
            )
            # Only SQL types are introspectable via SQLAlchemy; for the others
            # the MCP agent discovers structure at query time.
            if conn.connection_type in SQL_TYPES:
                from apps.agents.db_connector import introspect_schema
                try:
                    schema = introspect_schema(conn)
                    conn.config['schema_metadata'] = schema
                    conn.save(update_fields=['config'])
                    messages.success(
                        request,
                        f"Connection '{conn.name}' created — {len(schema)} table(s) discovered.",
                    )
                except Exception as exc:
                    messages.warning(
                        request,
                        f"Connection '{conn.name}' saved, but schema introspection failed: {exc}",
                    )
            else:
                messages.success(request, f"Connection '{conn.name}' created.")
            return redirect('connection_list')
    else:
        # Allow ?type=<app> to preselect (used by the MCP topic form's
        # "create one →" link).
        initial = {}
        requested = request.GET.get('type')
        if requested in dict(Connection.CONNECTION_TYPES):
            initial['connection_type'] = requested
        form = ConnectionForm(initial=initial)
    return render(request, 'web/connections/form.html', {'form': form})


@login_required_web
def connection_edit(request, pk):
    conn = get_object_or_404(Connection, pk=pk, owner=request.user)
    if request.method == 'POST':
        form = ConnectionForm(request.POST)
        if form.is_valid():
            conn.name = form.cleaned_data['name']
            conn.connection_type = form.cleaned_data['connection_type']
            conn.config = form.build_config()
            conn.save(update_fields=['name', 'connection_type', 'config'])
            if conn.connection_type in SQL_TYPES:
                from apps.agents.db_connector import introspect_schema
                try:
                    schema = introspect_schema(conn)
                    conn.config['schema_metadata'] = schema
                    conn.save(update_fields=['config'])
                    messages.success(
                        request,
                        f"Connection '{conn.name}' updated — {len(schema)} table(s) discovered.",
                    )
                except Exception as exc:
                    messages.warning(
                        request,
                        f"Connection '{conn.name}' updated, but schema introspection failed: {exc}",
                    )
            else:
                messages.success(request, f"Connection '{conn.name}' updated.")
            return redirect('connection_list')
    else:
        initial = {'name': conn.name, 'connection_type': conn.connection_type}
        from apps.agents.connectors import CONNECTION_SPEC
        spec = CONNECTION_SPEC.get(conn.connection_type, {})
        for field in spec.get('fields', []):
            value = (conn.config or {}).get(field['name'], '')
            initial[f"{conn.connection_type}__{field['name']}"] = value
        form = ConnectionForm(initial=initial)
    return render(request, 'web/connections/form.html', {'form': form, 'editing': conn})


@login_required_web
def connection_delete(request, pk):
    conn = get_object_or_404(Connection, pk=pk, owner=request.user)
    if request.method == 'POST':
        name = conn.name
        conn.delete()  # Topic.connection is SET_NULL, so dependent topics survive
        messages.success(request, f"Connection '{name}' deleted.")
    return redirect('connection_list')
