import os
import time
import base64

import requests

from . import registry

_session = None
_org = None
_repos = None
_search_cache: dict[str, tuple[float, list]] = {}
_file_cache: dict[str, tuple[float, dict]] = {}
_last_search_time = 0.0

SEARCH_COOLDOWN = 6.5  # GitHub allows 10 searches/min — 6s between calls is safe
CACHE_TTL = 300  # Cache results for 5 minutes


def _get_session() -> requests.Session:
    global _session, _org, _repos
    if _session is None:
        token = os.getenv("GITHUB_TOKEN", "")
        _org = os.getenv("GITHUB_ORG", "")
        repos_str = os.getenv("GITHUB_REPOS", "")
        _repos = [r.strip() for r in repos_str.split(",") if r.strip()] if repos_str else []
        _session = requests.Session()
        _session.headers.update({
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github.v3+json",
        })
    return _session


def _get_org() -> str:
    _get_session()
    return _org


def _get_repos() -> list[str]:
    _get_session()
    return _repos


def _rate_limit_search():
    global _last_search_time
    now = time.time()
    elapsed = now - _last_search_time
    if elapsed < SEARCH_COOLDOWN:
        time.sleep(SEARCH_COOLDOWN - elapsed)
    _last_search_time = time.time()


@registry.register(
    name="github_search_code",
    description="Search for code across the configured GitHub organization's repositories. Returns matching file paths. Note: GitHub limits to 10 searches per minute, so make searches count — use specific terms.",
    parameters_schema={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Code search query (function name, error message, class name, etc.). Be specific to avoid wasting rate-limited searches."
            },
            "repo": {
                "type": "string",
                "description": "Specific repo to search in (e.g. 'orders-api'). If omitted, searches all configured repos."
            },
            "file_extension": {
                "type": "string",
                "description": "Filter by file extension (e.g. 'py', 'ts', 'go')"
            }
        },
        "required": ["query"]
    }
)
def github_search_code(query: str, repo: str = None, file_extension: str = None) -> list[dict]:
    session = _get_session()
    org = _get_org()

    search_query = query
    if repo:
        search_query += f" repo:{org}/{repo}"
    else:
        search_query += f" org:{org}"
    if file_extension:
        search_query += f" extension:{file_extension}"

    cache_key = search_query.lower().strip()
    if cache_key in _search_cache:
        cached_time, cached_result = _search_cache[cache_key]
        if time.time() - cached_time < CACHE_TTL:
            return cached_result

    _rate_limit_search()

    response = session.get(
        "https://api.github.com/search/code",
        params={"q": search_query, "per_page": 10},
        timeout=30
    )

    if response.status_code == 403:
        retry_after = int(response.headers.get("Retry-After", 60))
        return [{"error": f"GitHub rate limit hit. Resets in {retry_after}s. Try fewer, more specific searches."}]

    response.raise_for_status()
    data = response.json()

    results = []
    for item in data.get("items", [])[:10]:
        results.append({
            "repo": item["repository"]["name"],
            "path": item["path"],
            "url": item["html_url"],
            "score": item.get("score", 0),
        })

    _search_cache[cache_key] = (time.time(), results)
    return results


@registry.register(
    name="github_read_file",
    description="Read the contents of a specific file from a GitHub repository. This uses the Contents API (5000 req/hr) — much higher limit than search.",
    parameters_schema={
        "type": "object",
        "properties": {
            "repo": {
                "type": "string",
                "description": "Repository name (e.g. 'orders-api', 'web-app')"
            },
            "path": {
                "type": "string",
                "description": "File path within the repo (e.g. 'src/services/payment.py')"
            },
            "ref": {
                "type": "string",
                "description": "Branch or commit SHA. Defaults to the repo's default branch."
            }
        },
        "required": ["repo", "path"]
    }
)
def github_read_file(repo: str, path: str, ref: str = None) -> dict:
    session = _get_session()
    org = _get_org()

    cache_key = f"{org}/{repo}/{path}/{ref or 'default'}"
    if cache_key in _file_cache:
        cached_time, cached_result = _file_cache[cache_key]
        if time.time() - cached_time < CACHE_TTL:
            return cached_result

    url = f"https://api.github.com/repos/{org}/{repo}/contents/{path}"
    params = {}
    if ref:
        params["ref"] = ref

    response = session.get(url, params=params, timeout=30)
    response.raise_for_status()
    data = response.json()

    if data.get("type") != "file":
        return {"error": f"Path is a {data.get('type')}, not a file"}

    content = base64.b64decode(data["content"]).decode("utf-8", errors="replace")

    if len(content) > 8000:
        content = content[:8000] + "\n...[truncated — file too large, request specific line range]"

    result = {
        "repo": repo,
        "path": path,
        "size": data.get("size", 0),
        "content": content,
        "sha": data.get("sha", ""),
    }

    _file_cache[cache_key] = (time.time(), result)
    return result


@registry.register(
    name="github_list_repos",
    description="List available GitHub repositories configured for code search.",
    parameters_schema={
        "type": "object",
        "properties": {},
        "required": []
    }
)
def github_list_repos() -> list[str]:
    return _get_repos()
