import os

import requests

from . import registry


def _get_url() -> str:
    """Glean MCP endpoint, e.g. https://your-company-be.glean.com/mcp/default"""
    return os.getenv("GLEAN_MCP_URL", "").strip()


def _get_token() -> str | None:
    """Bearer token for the Glean MCP endpoint (GLEAN_API_TOKEN)."""
    return os.getenv("GLEAN_API_TOKEN", "").strip() or None


def _call_glean_mcp(method: str, arguments: dict, timeout: int = 20) -> dict:
    token = _get_token()
    url = _get_url()
    if not token or not url:
        return {"error": "Glean is not configured. Set GLEAN_MCP_URL and GLEAN_API_TOKEN."}

    payload = {
        "jsonrpc": "2.0",
        "method": "tools/call",
        "id": 1,
        "params": {
            "name": method,
            "arguments": arguments,
        }
    }

    try:
        resp = requests.post(url, json=payload, headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }, timeout=timeout)

        if resp.status_code != 200:
            return {"error": f"Glean API returned {resp.status_code}: {resp.text[:200]}"}

        result = resp.json()
        content = result.get("result", {}).get("content", [])
        text_parts = [c.get("text", "") for c in content if c.get("type") == "text"]
        return {"status": "success", "data": "\n".join(text_parts)}

    except requests.Timeout:
        return {"error": f"Glean request timed out ({timeout}s)"}
    except Exception as e:
        return {"error": f"Glean request failed: {str(e)}"}


@registry.register(
    name="glean_search",
    description="Search the company knowledge base (wiki, chat, Jira, docs, etc.) via Glean. Use short keywords, not full sentences. Great for finding architecture docs, past incidents, runbooks, or team context.",
    parameters_schema={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Short keyword search (e.g. 'search latency checkout', 'payment timeout provider'). Use targeted discriminative keywords."
            },
            "app": {
                "type": "string",
                "description": "Filter to specific source: confluence, slack, jira, gdrive, etc."
            },
            "num_results": {
                "type": "integer",
                "description": "Number of results (default 10, max 50)"
            }
        },
        "required": ["query"]
    }
)
def glean_search(query: str, app: str = None, num_results: int = 10) -> dict:
    args = {"query": query, "num_results": min(num_results, 50)}
    if app:
        args["app"] = app
    return _call_glean_mcp("search", args)


@registry.register(
    name="glean_chat",
    description="Ask Glean AI a complex question that needs synthesis across multiple company docs. Use this for 'how does X work?', 'what's our policy on Y?', 'summarize the incident from last week'. More expensive than search — prefer glean_search for simple lookups.",
    parameters_schema={
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "Natural language question about company knowledge"
            }
        },
        "required": ["question"]
    }
)
def glean_chat(question: str) -> dict:
    return _call_glean_mcp("chat", {"message": question}, timeout=45)
