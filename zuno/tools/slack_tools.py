import os
import re

import requests

from . import registry


def _md_to_slack(text: str) -> str:
    # Headers: ## Heading → *Heading*
    text = re.sub(r'^#{1,3}\s+(.+)$', r'*\1*', text, flags=re.MULTILINE)

    # Bold: **text** → *text*
    text = re.sub(r'\*\*(.+?)\*\*', r'*\1*', text)

    # Italic: _text_ stays the same in Slack
    # Inline code: `code` stays the same in Slack
    # Code blocks: ```code``` stays the same in Slack

    # Links: [text](url) → <url|text>
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<\2|\1>', text)

    # Bullet lists: - item → • item
    text = re.sub(r'^[\-\*]\s+', '• ', text, flags=re.MULTILINE)

    return text


@registry.register(
    name="slack_notify",
    description="Post a message to the team's bug-triage Slack channel (SLACK_CHANNEL). Always ask the user for permission before calling this, unless severity is 'critical'.",
    parameters_schema={
        "type": "object",
        "properties": {
            "message": {
                "type": "string",
                "description": "The message content to post (supports markdown formatting — will be auto-converted to Slack format)"
            },
            "bug_key": {
                "type": "string",
                "description": "Related Jira bug key for link formatting"
            },
            "severity": {
                "type": "string",
                "enum": ["info", "warning", "critical"],
                "description": "Message severity: info (green), warning (yellow), critical (red)"
            }
        },
        "required": ["message"]
    }
)
def slack_notify(message: str, bug_key: str = None, severity: str = "info") -> str:
    webhook_url = os.getenv("SLACK_WEBHOOK_URL", "")
    if not webhook_url:
        return "Slack webhook not configured. Message not sent."

    jira_url = os.getenv("JIRA_URL", "").rstrip("/")
    color_map = {"info": "#36a64f", "warning": "#ff9900", "critical": "#ff0000"}
    color = color_map.get(severity, "#36a64f")
    emoji_map = {"info": "mag", "warning": "warning", "critical": "rotating_light"}
    emoji = emoji_map.get(severity, "mag")

    slack_message = _md_to_slack(message)

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f":{emoji}: Zuno"}
        },
    ]

    if bug_key:
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*<{jira_url}/browse/{bug_key}|{bug_key}>*" if jira_url else f"*{bug_key}*"}
        })

    blocks.append({
        "type": "section",
        "text": {"type": "mrkdwn", "text": slack_message[:3000]}
    })

    blocks.append({
        "type": "context",
        "elements": [{"type": "mrkdwn", "text": "🧠 Zuno · AI Bug Intelligence"}]
    })

    payload = {
        "blocks": blocks,
        "attachments": [{"color": color, "blocks": []}],
    }
    if severity == "critical":
        payload["text"] = f"🚨 CRITICAL: {bug_key or 'Bug Alert'}"

    response = requests.post(webhook_url, json=payload, timeout=15)
    response.raise_for_status()
    return f"Message posted to Slack (severity: {severity})"
