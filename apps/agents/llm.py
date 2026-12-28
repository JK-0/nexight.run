# Workflow: docs/06-chat-workflow.md → "Agent Architecture > LLM Configuration"
from langchain_openai import ChatOpenAI
from django.conf import settings

from .model_catalog import is_allowed


def get_llm(model=None):
    """Build the chat LLM for an agent run.

    ``model`` is an optional per-topic OpenRouter model ID (e.g. the value of
    Topic.llm_model). It is honoured only if it's in the curated catalog;
    anything else falls back to settings.LLM_MODEL so a stale or unknown value
    can never reach the API. All models share one OpenRouter key + base_url.
    """
    chosen = model if is_allowed(model) else settings.LLM_MODEL
    kwargs = {
        'model': chosen,
        'api_key': settings.LLM_API_KEY,
        'temperature': 0,
    }
    if settings.LLM_BASE_URL:
        kwargs['base_url'] = settings.LLM_BASE_URL
    return ChatOpenAI(**kwargs)
