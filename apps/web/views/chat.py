# Workflow: docs/06-chat-workflow.md → "Step 1: Load Chat Panel" + "Step 2: Send Message"
from django.shortcuts import render, get_object_or_404
from django.http import HttpResponse

from apps.db.models import Topic, Chat, ChatThread, ChatMessage
from apps.web.decorators import login_required_web
from apps.agents.model_catalog import MODEL_CATALOG, model_label, is_allowed


def _get_chat_context(request, topic_id, thread=None):
    """Shared helper to build context for chat panel rendering."""
    topic = get_object_or_404(Topic, id=topic_id, status='active', created_by=request.user)
    chat, _ = Chat.objects.get_or_create(topic=topic, user=request.user)
    if thread is None:
        thread = chat.threads.filter(is_active=True).first()
        if not thread:
            thread = ChatThread.objects.create(chat=chat)
    threads = chat.threads.order_by('-last_activity')
    messages = thread.messages.order_by('created_at')
    return {
        'topic': topic,
        'chat': chat,
        'thread': thread,
        'threads': threads,
        'messages': messages,
        # Per-chat model picker (temporary override; resets on reload).
        'model_catalog': MODEL_CATALOG,
        'topic_model_label': model_label(topic.llm_model) if topic.llm_model else '',
    }


@login_required_web
def chat_panel(request, topic_id):
    """HTMX: returns chat panel partial for selected topic."""
    ctx = _get_chat_context(request, topic_id)
    return render(request, 'web/chat/panel.html', ctx)


@login_required_web
def send_message(request, topic_id):
    """HTMX POST: user sends a question, gets AI response."""
    topic = get_object_or_404(Topic, id=topic_id, status='active', created_by=request.user)
    chat, _ = Chat.objects.get_or_create(topic=topic, user=request.user)
    thread = chat.threads.filter(is_active=True).first()
    if not thread:
        thread = ChatThread.objects.create(chat=chat)

    question = request.POST.get('question', '').strip()
    if not question:
        return HttpResponse('')

    ChatMessage.objects.create(thread=thread, role='user', content=question)

    if thread.title == 'New conversation':
        thread.title = question[:50]
        thread.save(update_fields=['title'])

    # Temporary per-chat model override (not stored); blank/unknown → topic default.
    model = (request.POST.get('model') or '').strip()
    model = model if is_allowed(model) else None

    from apps.agents.service import query_topic
    result = query_topic(topic, question, model=model)

    response_parts = []
    if result.get('insights'):
        response_parts.append(result['insights'])
    if result.get('error'):
        response_parts.append(f"⚠️ {result['error']}")

    response_text = "\n\n".join(response_parts) or "No response generated."

    metadata = {}
    if result.get('sql_query'):
        metadata['sql'] = result['sql_query']
    if result.get('data_result'):
        metadata['data'] = result['data_result']
    if result.get('citations'):
        metadata['citations'] = result['citations']

    ChatMessage.objects.create(
        thread=thread, role='assistant',
        content=response_text, metadata=metadata,
    )

    messages = thread.messages.order_by('created_at')
    return render(request, 'web/chat/messages.html', {'messages': messages})


@login_required_web
def new_thread(request, topic_id):
    """HTMX POST: create a new thread and reload chat panel."""
    topic = get_object_or_404(Topic, id=topic_id, status='active', created_by=request.user)
    chat, _ = Chat.objects.get_or_create(topic=topic, user=request.user)
    chat.threads.update(is_active=False)
    thread = ChatThread.objects.create(chat=chat, is_active=True)
    ctx = _get_chat_context(request, topic_id, thread=thread)
    return render(request, 'web/chat/panel.html', ctx)


@login_required_web
def switch_thread(request, topic_id, thread_id):
    """HTMX GET: switch to an existing thread."""
    topic = get_object_or_404(Topic, id=topic_id, status='active', created_by=request.user)
    chat, _ = Chat.objects.get_or_create(topic=topic, user=request.user)
    chat.threads.update(is_active=False)
    thread = get_object_or_404(ChatThread, id=thread_id, chat=chat)
    thread.is_active = True
    thread.save(update_fields=['is_active'])
    ctx = _get_chat_context(request, topic_id, thread=thread)
    return render(request, 'web/chat/panel.html', ctx)
