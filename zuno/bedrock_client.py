import os
import sys
import boto3
from rich.console import Console

from .auth import is_aws_expired_error, ensure_aws_auth

console = Console()

ARN_PREFIX = os.getenv("BEDROCK_ARN_PREFIX", "")

MODELS = {
    "haiku": {"arn": f"{ARN_PREFIX}/{os.getenv('BEDROCK_HAIKU_ID', '')}", "name": "Claude Haiku 4.5", "speed": "⚡⚡⚡", "intelligence": "★★☆☆"},
    "sonnet": {"arn": f"{ARN_PREFIX}/{os.getenv('BEDROCK_SONNET_ID', '')}", "name": "Claude Sonnet 4.6", "speed": "⚡⚡", "intelligence": "★★★☆"},
    "opus": {"arn": f"{ARN_PREFIX}/{os.getenv('BEDROCK_OPUS_ID', '')}", "name": "Claude Opus 4.6", "speed": "⚡", "intelligence": "★★★★"},
}

DEFAULT_MODEL = os.getenv("BEDROCK_DEFAULT_MODEL", "opus")


class BedrockClient:
    provider = "bedrock"
    provider_label = "AWS Bedrock"
    models = MODELS

    def __init__(self, model_id: str = None, region: str = None):
        self.model_id = model_id or os.getenv("BEDROCK_MODEL_ID", MODELS[DEFAULT_MODEL]["arn"])
        # No hardcoded default: fall back to AWS_REGION, AWS_DEFAULT_REGION, then the
        # AWS profile's own region (boto3 resolves that when region_name is None).
        self.region = region or os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or None
        self.client = boto3.client("bedrock-runtime", region_name=self.region)
        self._current_model_key = self._resolve_model_key(self.model_id)

    def _resolve_model_key(self, arn: str) -> str:
        for key, info in MODELS.items():
            if info["arn"] == arn:
                return key
        return "opus"

    @property
    def current_model_name(self) -> str:
        return MODELS.get(self._current_model_key, {}).get("name", "Unknown")

    @property
    def current_model_key(self) -> str:
        return self._current_model_key

    def switch_model(self, model_key: str) -> bool:
        if model_key not in MODELS:
            return False
        self.model_id = MODELS[model_key]["arn"]
        self._current_model_key = model_key
        return True

    def _reinit_client(self):
        """Recreate the boto3 client after re-authentication."""
        self.client = boto3.client("bedrock-runtime", region_name=self.region)

    def _try_reauth(self) -> bool:
        """Attempt re-authentication. Interactive in CLI, raises in bot."""
        if sys.stdin.isatty():
            console.print()
            if ensure_aws_auth():
                self._reinit_client()
                return True
        else:
            console.print("[red]AWS SSO expired. Run: aws sso login --profile $AWS_PROFILE[/red]")
        return False

    def converse(self, system_prompt: str, messages: list, tool_config: dict = None) -> dict:
        kwargs = {
            "modelId": self.model_id,
            "system": [{"text": system_prompt}],
            "messages": messages,
            "inferenceConfig": {
                "maxTokens": 4096,
                "temperature": 0.3,
            },
        }
        if tool_config and tool_config.get("tools"):
            kwargs["toolConfig"] = tool_config

        try:
            response = self.client.converse(**kwargs)
            return response
        except Exception as e:
            if is_aws_expired_error(e):
                if self._try_reauth():
                    return self.client.converse(**kwargs)
            raise

    def converse_stream(self, system_prompt: str, messages: list, tool_config: dict = None):
        kwargs = {
            "modelId": self.model_id,
            "system": [{"text": system_prompt}],
            "messages": messages,
            "inferenceConfig": {
                "maxTokens": 4096,
                "temperature": 0.3,
            },
        }
        if tool_config and tool_config.get("tools"):
            kwargs["toolConfig"] = tool_config

        try:
            response = self.client.converse_stream(**kwargs)
            return response["stream"]
        except Exception as e:
            if is_aws_expired_error(e):
                if self._try_reauth():
                    response = self.client.converse_stream(**kwargs)
                    return response["stream"]
            raise

    def test_connection(self) -> bool:
        try:
            response = self.converse(
                system_prompt="You are a helpful assistant.",
                messages=[{"role": "user", "content": [{"text": "Say ok"}]}]
            )
            return response.get("stopReason") == "end_turn"
        except Exception as e:
            console.print(f"[red]Bedrock connection failed: {e}[/red]")
            return False
