"""Curated chat-model catalog — served through OpenRouter.

Every chat model is reached via OpenRouter's OpenAI-compatible API
(settings.LLM_BASE_URL = https://openrouter.ai/api/v1), so adding a model is
just adding its OpenRouter ID below — no new SDK and no new API key. Browse the
full list of IDs at https://openrouter.ai/models.

Only list models with solid tool/function-calling support: the SQL and MCP
agents route through tool calls, and a model that can't call tools will fail
those topics. The picker in the topic settings (templates/web/topics/detail.html)
is built from MODEL_CATALOG; get_llm() and topic_update() validate against
ALLOWED_MODELS so a stale/forged value can never reach the API.
"""

# [(provider_label, [(openrouter_id, human_label), ...]), ...]
MODEL_CATALOG = [
    ("OpenAI", [
        ("openai/gpt-4o-mini", "GPT-4o mini — fast & cheap"),
        ("openai/gpt-4o", "GPT-4o"),
        ("openai/gpt-4.1", "GPT-4.1"),
    ]),
    ("Anthropic", [
        ("anthropic/claude-3.5-haiku", "Claude 3.5 Haiku — fast"),
        ("anthropic/claude-3.7-sonnet", "Claude 3.7 Sonnet"),
        ("anthropic/claude-sonnet-4", "Claude Sonnet 4"),
    ]),
    ("Google", [
        ("google/gemini-2.0-flash-001", "Gemini 2.0 Flash"),
        ("google/gemini-2.5-pro", "Gemini 2.5 Pro"),
    ]),
    ("Meta", [
        ("meta-llama/llama-3.3-70b-instruct", "Llama 3.3 70B"),
    ]),
    ("Mistral", [
        ("mistralai/mistral-large", "Mistral Large"),
    ]),
    # Free OpenRouter models (tool-calling capable, so they work for SQL/MCP too).
    # Free = rate-limited and the endpoints may log/train on prompts — fine for
    # dev/testing, NOT for production customer data. These IDs can disappear when
    # OpenRouter rotates its free endpoints; re-check at https://openrouter.ai/models.
    ("Free (testing)", [
        ("meta-llama/llama-3.3-70b-instruct:free", "Llama 3.3 70B (free)"),
        ("qwen/qwen3-next-80b-a3b-instruct:free", "Qwen3 Next 80B (free)"),
        ("qwen/qwen3-coder:free", "Qwen3 Coder (free)"),
        ("openai/gpt-oss-120b:free", "GPT-OSS 120B (free)"),
        ("z-ai/glm-4.5-air:free", "GLM 4.5 Air (free)"),
        ("deepseek/deepseek-v4-flash:free", "DeepSeek V4 Flash (free)"),
    ]),
]

# Default chat model when a topic hasn't picked one (matches settings.LLM_MODEL).
DEFAULT_MODEL = "openai/gpt-4o-mini"

# Flat set of valid IDs, used to validate user/topic-supplied model strings.
ALLOWED_MODELS = {mid for _, models in MODEL_CATALOG for mid, _ in models}


def is_allowed(model_id):
    return bool(model_id) and model_id in ALLOWED_MODELS


def model_label(model_id):
    for _, models in MODEL_CATALOG:
        for mid, label in models:
            if mid == model_id:
                return label
    return model_id or DEFAULT_MODEL
