import os
import re
from datetime import datetime, timedelta
from typing import Optional

import requests
from requests.auth import HTTPBasicAuth

from . import registry

_auth = None
_url = None


def _get_auth() -> HTTPBasicAuth:
    global _auth, _url
    if _auth is None:
        _url = os.getenv("JIRA_URL", "").rstrip("/")
        email = os.getenv("JIRA_EMAIL", "")
        token = os.getenv("JIRA_API_TOKEN", "")
        _auth = HTTPBasicAuth(email, token)
    return _auth


def _get_url() -> str:
    _get_auth()
    return _url


def _extract_text_from_adf(adf: dict) -> str:
    text_parts = []

    def extract(node):
        if isinstance(node, dict):
            if node.get("type") == "text":
                text_parts.append(node.get("text", ""))
            elif node.get("type") == "codeBlock":
                code_content = []
                for child in node.get("content", []):
                    if child.get("type") == "text":
                        code_content.append(child.get("text", ""))
                if code_content:
                    text_parts.append(f"\n```\n{''.join(code_content)}\n```\n")
            for child in node.get("content", []):
                extract(child)
        elif isinstance(node, list):
            for item in node:
                extract(item)

    extract(adf)
    return "".join(text_parts)


@registry.register(
    name="jira_search_bugs",
    description="Search for bugs on the Jira board. Returns a list of recent bugs with key, summary, priority, and status.",
    parameters_schema={
        "type": "object",
        "properties": {
            "jql": {
                "type": "string",
                "description": "Custom JQL query. If omitted, searches recent open bugs in the configured project (JIRA_PROJECT_KEY)."
            },
            "days_lookback": {
                "type": "integer",
                "description": "How many days back to search. Default 7."
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of bugs to return. Default 10."
            }
        },
        "required": []
    }
)
def jira_search_bugs(jql: str = None, days_lookback: int = None, max_results: int = None) -> list[dict]:
    if days_lookback is None:
        days_lookback = int(os.getenv("DAYS_LOOKBACK", "7"))
    if max_results is None:
        max_results = int(os.getenv("MAX_BUGS_PER_RUN", "10"))
    project_key = os.getenv("JIRA_PROJECT_KEY", "PROJ")

    if jql is None and os.getenv("JIRA_BUG_JQL", "").strip():
        jql = os.getenv("JIRA_BUG_JQL").strip()

    if jql is None:
        since_date = (datetime.now() - timedelta(days=days_lookback)).strftime("%Y-%m-%d")
        jql = (
            f"project = {project_key} "
            f"AND type IN (Bug, Incident) "
            f"AND status IN ('Open', 'To Do', 'New', 'Backlog') "
            f"AND created >= '{since_date}' "
            f"ORDER BY created DESC"
        )

    response = requests.post(
        f"{_get_url()}/rest/api/3/search/jql",
        auth=_get_auth(),
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        json={
            "jql": jql,
            "maxResults": max_results,
            "fields": ["summary", "priority", "status", "created", "assignee", "labels"]
        },
        timeout=30
    )
    response.raise_for_status()
    data = response.json()

    bugs = []
    for issue in data.get("issues", []):
        fields = issue.get("fields", {})
        priority = fields.get("priority", {})
        status = fields.get("status", {})
        assignee = fields.get("assignee")
        bugs.append({
            "key": issue["key"],
            "summary": fields.get("summary", ""),
            "priority": priority.get("name", "Medium") if priority else "Medium",
            "status": status.get("name", "Unknown") if status else "Unknown",
            "created": fields.get("created", ""),
            "assignee": assignee.get("displayName") if assignee else "Unassigned",
            "labels": fields.get("labels", []),
        })

    return bugs


@registry.register(
    name="jira_get_bug",
    description="Fetch full details of a specific Jira bug including description, stack traces, error messages, and affected files.",
    parameters_schema={
        "type": "object",
        "properties": {
            "bug_key": {
                "type": "string",
                "description": "Jira issue key, e.g. PROJ-123"
            }
        },
        "required": ["bug_key"]
    }
)
def jira_get_bug(bug_key: str) -> dict:
    response = requests.get(
        f"{_get_url()}/rest/api/3/issue/{bug_key}",
        auth=_get_auth(),
        headers={"Accept": "application/json"},
        params={"fields": "summary,description,priority,status,reporter,assignee,labels,components,created,updated,comment"},
        timeout=30
    )
    response.raise_for_status()
    issue = response.json()
    fields = issue.get("fields", {})

    description_raw = fields.get("description")
    if isinstance(description_raw, dict):
        description = _extract_text_from_adf(description_raw)
    else:
        description = description_raw or ""

    stack_trace = _extract_stack_trace(description)
    error_message = _extract_error_message(description)
    affected_files = _extract_file_references(description)

    priority = fields.get("priority")
    status = fields.get("status")
    reporter = fields.get("reporter")
    assignee = fields.get("assignee")

    comments = []
    comment_data = fields.get("comment", {})
    for c in comment_data.get("comments", [])[-5:]:
        body = c.get("body", "")
        if isinstance(body, dict):
            body = _extract_text_from_adf(body)
        author = c.get("author", {}).get("displayName", "Unknown")
        comments.append(f"{author}: {body[:300]}")

    return {
        "key": bug_key,
        "summary": fields.get("summary", ""),
        "description": description[:3000],
        "priority": priority.get("name", "Medium") if priority else "Medium",
        "status": status.get("name", "Unknown") if status else "Unknown",
        "reporter": reporter.get("displayName", "Unknown") if reporter else "Unknown",
        "assignee": assignee.get("displayName") if assignee else "Unassigned",
        "labels": fields.get("labels", []),
        "components": [c.get("name", "") for c in fields.get("components", [])],
        "created": fields.get("created", ""),
        "updated": fields.get("updated", ""),
        "stack_trace": stack_trace,
        "error_message": error_message,
        "affected_files": affected_files,
        "recent_comments": comments,
        "url": f"{_get_url()}/browse/{bug_key}"
    }


@registry.register(
    name="jira_add_comment",
    description="Add a comment to a Jira bug. Use this to post investigation findings back to the ticket.",
    parameters_schema={
        "type": "object",
        "properties": {
            "bug_key": {"type": "string", "description": "Jira issue key"},
            "comment": {"type": "string", "description": "Comment text to post"}
        },
        "required": ["bug_key", "comment"]
    }
)
def jira_add_comment(bug_key: str, comment: str) -> str:
    response = requests.post(
        f"{_get_url()}/rest/api/3/issue/{bug_key}/comment",
        auth=_get_auth(),
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        json={
            "body": {
                "type": "doc",
                "version": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": comment}]
                    }
                ]
            }
        },
        timeout=30
    )
    response.raise_for_status()
    return f"Comment added to {bug_key}"


def _extract_stack_trace(description: str) -> Optional[str]:
    patterns = [
        r"```[\s\S]*?((?:at |#\d+ |PHP |Fatal |Exception|Traceback|panic:|goroutine )[\s\S]*?)```",
        r"((?:PHP Fatal error|Exception|Error|Traceback|panic:)[\s\S]{0,2000})",
    ]
    for pattern in patterns:
        match = re.search(pattern, description, re.IGNORECASE)
        if match:
            return match.group(1).strip()[:2000]
    return None


def _extract_error_message(description: str) -> Optional[str]:
    patterns = [
        r"Error[:\s]+([^\n]+)",
        r"Exception[:\s]+([^\n]+)",
        r"Fatal[:\s]+([^\n]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, description, re.IGNORECASE)
        if match:
            return match.group(1).strip()[:500]
    return None


def _extract_file_references(description: str) -> list[str]:
    pattern = (
        r"([A-Za-z0-9_./\\-]*[A-Za-z0-9_-]\."
        r"(?:php|jsx?|tsx?|mjs|cjs|vue|svelte|py|java|kts?|scala|rb|go|rs|cs|swift|ex|exs|c|cc|cpp|h|hpp))"
        r"(?![A-Za-z0-9])(?::\d+)?"
    )
    matches = re.findall(pattern, description)
    return sorted(set(matches))[:10]
