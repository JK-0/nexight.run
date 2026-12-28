"""Turn raw LLM/provider exceptions into short, actionable chat messages.

LLM calls (especially through OpenRouter) fail in ways the user can act on — most
often a 429 rate-limit on free models, or a 400 "invalid model". The MCP agent
runs its LLM call inside an async TaskGroup, so the raw failure otherwise surfaces
as the useless "unhandled errors in a TaskGroup (1 sub-exception)". This module
drills through ExceptionGroups and __cause__/__context__ chains to the real error
and phrases the fix: pick a different model.
"""

PICK = 'Pick a different model from the "Model" dropdown above and try again.'


def _leaves(exc):
    """Leaf exceptions reachable from exc through ExceptionGroup members and
    cause/context chains (dedup by identity)."""
    seen, out = set(), []

    def walk(e):
        if e is None or id(e) in seen:
            return
        seen.add(id(e))
        subs = getattr(e, "exceptions", None)  # ExceptionGroup / anyio task group
        if subs:
            for s in subs:
                walk(s)
        else:
            out.append(e)
        walk(getattr(e, "__cause__", None))
        walk(getattr(e, "__context__", None))

    walk(exc)
    return out


def _status(e):
    return getattr(e, "status_code", None) or getattr(
        getattr(e, "response", None), "status_code", None)


def _detail(e):
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        msg = body.get("message") or (body.get("error") or {}).get("message")
        if msg:
            return str(msg)
    return getattr(e, "message", None) or str(e)


def friendly_llm_error(exc, model=None):
    """A one-paragraph, user-facing explanation + suggestion for an LLM failure."""
    leaves = _leaves(exc)
    tag = f" ({model})" if model else ""

    status, detail = None, ""
    for e in leaves:
        s = _status(e)
        if s:
            status, detail = int(s), _detail(e)
            break

    if status == 429:
        return (f"This model{tag} is rate-limited right now (HTTP 429). Free models "
                f"hit their limits quickly. {PICK}")
    if status in (401, 403):
        return (f"The provider rejected this model{tag} (HTTP {status} - auth/permission). {PICK}")
    if status == 400:
        extra = f" - {detail}" if detail else ""
        return (f"This model{tag} isn't available or rejected the request (HTTP 400){extra}. {PICK}")
    if status and 500 <= status < 600:
        return (f"The model provider had a server error (HTTP {status}). Try again in a "
                f'moment, or pick a different model from the "Model" dropdown above.')

    names = " ".join(type(e).__name__ for e in leaves)
    if any(k in names for k in ("APIConnectionError", "ConnectError", "Timeout")):
        return ("Couldn't reach the model provider (network/timeout). Check the connection "
                f"and try again, or {PICK[0].lower()}{PICK[1:]}")

    base = detail or (str(leaves[0]) if leaves else str(exc))
    return f"This model{tag} failed to respond: {base[:200]}. {PICK}"
