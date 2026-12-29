"""LLM provider selection.

LLM_PROVIDER=anthropic|bedrock picks the backend. When unset, Anthropic is
used unless only Bedrock is configured.
"""
import os

PROVIDERS = ("anthropic", "bedrock")


def get_provider() -> str:
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if provider in PROVIDERS:
        return provider
    if not os.getenv("ANTHROPIC_API_KEY") and os.getenv("BEDROCK_ARN_PREFIX"):
        return "bedrock"
    return "anthropic"


def create_llm_client():
    if get_provider() == "bedrock":
        from .bedrock_client import BedrockClient
        return BedrockClient()
    from .anthropic_client import AnthropicClient
    return AnthropicClient()
