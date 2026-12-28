# Docs: docs/02-authentication-workflow.md → Step 1 (EmailForm), Step 2 (OTPForm)
# Docs: docs/03-templates-and-ui.md → "Styling Conventions" (INPUT_CLASS)
from django import forms

from apps.db.models import Connection, Topic
from apps.agents.connectors import (
    CONNECTION_SPEC, CONNECTION_TYPE_CHOICES, SQL_TYPES,
    TEXT, PASSWORD, NUMBER, TEXTAREA,
)

INPUT_CLASS = (
    "w-full px-4 py-3 border border-gray-300 rounded-lg "
    "focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
)
SELECT_CLASS = INPUT_CLASS + " bg-white"
TEXTAREA_CLASS = INPUT_CLASS + " font-mono text-sm"


class EmailForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={
        'class': INPUT_CLASS,
        'placeholder': 'you@example.com',
        'autofocus': True,
    }))


class OTPForm(forms.Form):
    token = forms.CharField(max_length=6, min_length=6, widget=forms.TextInput(attrs={
        'class': INPUT_CLASS + " text-center text-2xl tracking-widest",
        'placeholder': '000000',
        'inputmode': 'numeric',
        'autocomplete': 'one-time-code',
        'autofocus': True,
    }))


def _widget_for(field):
    """Build the right widget for a CONNECTION_SPEC field."""
    attrs = {'placeholder': field['placeholder']}
    kind = field['kind']
    if kind == TEXTAREA:
        return forms.Textarea(attrs={**attrs, 'class': TEXTAREA_CLASS, 'rows': 6})
    if kind == PASSWORD:
        return forms.PasswordInput(render_value=True, attrs={**attrs, 'class': INPUT_CLASS})
    if kind == NUMBER:
        return forms.NumberInput(attrs={**attrs, 'class': INPUT_CLASS})
    return forms.TextInput(attrs={**attrs, 'class': INPUT_CLASS})


class ConnectionForm(forms.Form):
    """Create a Connection of any type. Per-type credential fields are generated
    from apps.agents.connectors.CONNECTION_SPEC and namespaced `<type>__<field>`
    so each type's inputs are independent; only the selected type's fields are
    validated and saved into Connection.config."""

    name = forms.CharField(widget=forms.TextInput(attrs={
        'class': INPUT_CLASS, 'placeholder': 'My warehouse'}))
    connection_type = forms.ChoiceField(
        choices=CONNECTION_TYPE_CHOICES,
        widget=forms.Select(attrs={'class': SELECT_CLASS, 'x-model': 'ctype'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for ctype, info in CONNECTION_SPEC.items():
            for field in info['fields']:
                self.fields[f"{ctype}__{field['name']}"] = forms.CharField(
                    required=False, label=field['label'], widget=_widget_for(field))

    def type_field_groups(self):
        """For the template: [{type, label, fields:[BoundField]}] per connection type."""
        groups = []
        for ctype, info in CONNECTION_SPEC.items():
            bound = [self[f"{ctype}__{f['name']}"] for f in info['fields']]
            groups.append({'type': ctype, 'label': info['label'], 'fields': bound})
        return groups

    def clean(self):
        cleaned = super().clean()
        ctype = cleaned.get('connection_type')
        info = CONNECTION_SPEC.get(ctype)
        if info:
            for field in info['fields']:
                key = f"{ctype}__{field['name']}"
                if field['required'] and not (cleaned.get(key) or '').strip():
                    self.add_error(key, 'Required for this connection type.')
        return cleaned

    def build_config(self):
        """Assemble Connection.config from the selected type's fields only."""
        ctype = self.cleaned_data['connection_type']
        info = CONNECTION_SPEC[ctype]
        config = {}
        for field in info['fields']:
            value = self.cleaned_data.get(f"{ctype}__{field['name']}")
            if value not in (None, ''):
                config[field['name']] = value
        if info.get('default_port') and not config.get('port'):
            config['port'] = info['default_port']
        return config


class TopicForm(forms.Form):
    """Create a Topic of any kind. Structured topics bind a SQL Connection (and
    optional table subset posted as `selected_tables`); MCP topics pick one app
    and a matching Connection whose credentials are injected per tool call."""

    name = forms.CharField(widget=forms.TextInput(attrs={
        'class': INPUT_CLASS, 'placeholder': 'Sales analytics'}))
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={
        'class': TEXTAREA_CLASS, 'rows': 2, 'placeholder': 'What can people ask here?'}))
    kind = forms.ChoiceField(
        choices=Topic.KIND_CHOICES,
        widget=forms.RadioSelect(attrs={'x-model': 'kind'}))

    # structured (SQL)
    connection = forms.ModelChoiceField(
        queryset=Connection.objects.none(), required=False,
        widget=forms.Select(attrs={
            'class': SELECT_CLASS,
            'hx-get': '/topics/tables/',
            'hx-target': '#table-picker',
            'hx-trigger': 'load, change',
        }))
    business_context = forms.CharField(required=False, widget=forms.Textarea(attrs={
        'class': TEXTAREA_CLASS, 'rows': 4,
        'placeholder': 'Describe column meanings, table relationships, business logic…'}))

    # mcp (tools): pick one app → load its matching connections via HTMX
    mcp_app = forms.ChoiceField(
        required=False, choices=[('', '— Select an app —')] + CONNECTION_TYPE_CHOICES,
        widget=forms.Select(attrs={
            'class': SELECT_CLASS,
            'hx-get': '/topics/connections/',
            'hx-target': '#mcp-config',
            'hx-trigger': 'change',
        }))
    mcp_connection = forms.ModelChoiceField(queryset=Connection.objects.none(), required=False)
    mcp_server_url = forms.CharField(required=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields['connection'].queryset = Connection.objects.filter(
                owner=user, is_active=True, connection_type__in=SQL_TYPES).order_by('name')
            self.fields['mcp_connection'].queryset = Connection.objects.filter(
                owner=user, is_active=True).order_by('name')

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get('kind')
        if kind == 'structured' and not cleaned.get('connection'):
            self.add_error('connection', 'Pick a connection for a structured (SQL) topic.')
        if kind == 'mcp':
            app = cleaned.get('mcp_app')
            conn = cleaned.get('mcp_connection')
            if not app:
                self.add_error('mcp_app', 'Pick an app.')
            if not conn:
                self.add_error('mcp_connection', 'Pick a connection for this app.')
            elif app and conn.connection_type != app:
                self.add_error('mcp_connection', f'That connection is not a "{app}" connection.')
        return cleaned
