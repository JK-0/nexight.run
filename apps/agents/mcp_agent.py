"""
MCP Agent — connects to the Nexight MCP server and runs a ReAct tool loop.

Loads tools per enabled app (langchain-mcp-adapters 0.2.x), injects each app's
credentials into tool calls server-side (never via the LLM, so large secrets like
service-account JSON stay out of the prompt), and iterates the LLM's tool calls
until it produces a final answer.

Per-topic config lives in Topic.context_metadata['mcp_config']:
    {
      "mcp_server_url": "https://mcp.nexight.run",
      "enabled_apps": ["bigquery", "dynamodb", ...],
      "credentials": {
         "bigquery":  {"project": "...", "service_account_json": "..."},
         "dynamodb":  {"region": "...", "aws_access_key_id": "...", "aws_secret_access_key": "..."}
      }
    }
The keys inside each app's credentials dict must match that app's tool argument
names; they are merged into every tool call for that app.
"""

import asyncio
from contextlib import AsyncExitStack

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

MAX_ITERATIONS = 10

SYSTEM_PROMPT = (
    "You are a data analyst assistant with tools to query databases and services "
    "(SQL, NoSQL document, and key-value stores) and answer questions about their data.\n\n"
    "Be efficient — use the fewest tool calls that fully answer the question:\n"
    "1. If the question only needs the list of tables/collections (e.g. 'how many "
    "tables', 'what tables exist'), call the list tool once and answer directly. Do "
    "NOT describe or sample every table.\n"
    "2. Only describe or sample a table when you need its columns to build a query.\n"
    "3. For data questions, write one precise read-only query and run it, then answer "
    "in plain language citing the key numbers.\n"
    "Answer as soon as you have enough information; don't keep exploring.\n\n"
    "Only call tools that are available to you. Connection credentials are provided "
    "automatically — never ask for them and never put credentials in a query."
)


class MCPAgent:
    def __init__(self, llm, topic):
        self.llm = llm
        self.topic = topic

    def _get_mcp_config(self) -> dict:
        meta = self.topic.context_metadata or {}
        return meta.get('mcp_config', {})

    def invoke(self, question: str) -> dict:
        # Do all Django ORM work HERE, in the sync request context — never inside
        # the asyncio.run() below. Django DB connections don't survive that async/
        # threadpool boundary cleanly (Neon drops them → "connection already
        # closed" / "SSL connection closed"), so we resolve the key up front and
        # pass only plain data into the async coroutine.
        from apps.db.models import MCPAPIKey
        try:
            internal_key = MCPAPIKey.objects.get(
                name="nexight-internal-agent", is_active=True).key
        except MCPAPIKey.DoesNotExist:
            return {"insights": "", "error": "MCP server not configured. Run `python manage.py runmcp` first."}
        # Read the business context here (sync, ORM-safe) and pass it as plain
        # data into the coroutine — same reason as the API key above.
        business_context = self.topic.business_context or ''
        try:
            result = asyncio.run(self._run(question, internal_key, business_context))
            return {"insights": result, "error": ""}
        except Exception as e:
            # The LLM call runs inside an async TaskGroup, so a 429/400/etc.
            # arrives wrapped in an ExceptionGroup — unwrap it into a message the
            # user can act on (e.g. switch model) instead of "unhandled errors…".
            # Report the raw error to Sentry too (no-op if Sentry isn't configured).
            import sentry_sdk
            sentry_sdk.capture_exception(e)
            from .errors import friendly_llm_error
            return {"insights": "", "error": friendly_llm_error(e, getattr(self.llm, "model_name", None))}

    async def _run(self, question: str, internal_key: str, business_context: str = '') -> str:
        # No Django ORM in this coroutine — only HTTP (MCP) and LLM calls.
        mcp_config = self._get_mcp_config()
        enabled_apps = mcp_config.get('enabled_apps', [])
        server_url = mcp_config.get('mcp_server_url', 'http://localhost:8080')
        credentials = mcp_config.get('credentials', {})

        if not enabled_apps:
            return "No MCP apps configured for this topic."

        connections = {
            app: {
                "url": f"{server_url}/mcp/{app}/mcp",
                "transport": "streamable_http",
                "headers": {"Authorization": f"Bearer {internal_key}"},
            }
            for app in enabled_apps
        }
        client = MultiServerMCPClient(connections)

        # Hold one persistent MCP session per app for the whole ReAct loop. Tools
        # loaded from a live session reuse it, so each tool call is a single
        # CallTool on the open connection — instead of re-running initialize →
        # list → call → close (5+ round-trips) per call as sessionless tools do.
        # Each tool is tagged with its owning app so we can inject that app's
        # credentials into the call without routing them through the LLM.
        async with AsyncExitStack() as stack:
            tools, tool_index, tool_app = [], {}, {}
            for app in enabled_apps:
                session = await stack.enter_async_context(client.session(app))
                for tool in await load_mcp_tools(session):
                    tools.append(tool)
                    tool_index[tool.name] = tool
                    tool_app[tool.name] = app

            if not tools:
                return "No tools available from the MCP server."

            llm_with_tools = self.llm.bind_tools(tools)
            system = SYSTEM_PROMPT
            if business_context:
                system += f"\n\nBUSINESS CONTEXT (about this data — use it to interpret terms and pick the right tables/queries):\n{business_context}"
            messages = [SystemMessage(content=system), HumanMessage(content=question)]

            for _ in range(MAX_ITERATIONS):
                response = await llm_with_tools.ainvoke(messages)
                if not response.tool_calls:
                    return response.content or ""
                messages.append(response)

                for tc in response.tool_calls:
                    tool = tool_index.get(tc["name"])
                    if tool is None:
                        messages.append(ToolMessage(
                            content=f"Tool '{tc['name']}' not found.",
                            tool_call_id=tc["id"],
                        ))
                        continue
                    # Merge this app's credentials in; config values win for those keys.
                    args = {**tc["args"], **credentials.get(tool_app.get(tc["name"], ""), {})}
                    try:
                        result = await tool.ainvoke(args)
                    except Exception as e:
                        result = f"Tool error: {e}"
                    messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))

            return "Reached maximum iterations without a final answer."
