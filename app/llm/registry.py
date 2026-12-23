from dataclasses import dataclass
from typing import Literal

import httpx2

from app.llm.anthropic import AnthropicProvider
from app.llm.base import LLMProvider
from app.llm.openai_compat import OpenAICompatProvider


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    label: str
    kind: Literal["openai_compat", "anthropic"]
    # Fixed in code on purpose: an admin cannot point the server at an arbitrary address.
    base_url: str
    # Hints for the admin console only. Model names change; any name the provider accepts works.
    suggested_models: tuple[str, ...]
    token_param: str = "max_tokens"


PROVIDERS: dict[str, ProviderSpec] = {
    spec.name: spec
    for spec in (
        ProviderSpec(
            "openai", "OpenAI (GPT)", "openai_compat", "https://api.openai.com/v1",
            ("gpt-6-luna", "gpt-6.1-terra"), token_param="max_completion_tokens",
        ),
        ProviderSpec(
            "gemini", "Google Gemini", "openai_compat",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            ("gemini-helium", "gemini-3.5-flash-lite"),
        ),
        ProviderSpec(
            "anthropic", "Anthropic (Claude)", "anthropic", "https://api.anthropic.com",
            ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"),
        ),
        ProviderSpec(
            "deepseek", "DeepSeek", "openai_compat", "https://api.deepseek.com",
            ("deepseek-flash", "deepseek-v4-pro"),
        ),
        ProviderSpec(
            "groq", "Groq", "openai_compat", "https://api.groq.com/openai/v1",
            ("llama-3.1-8b-instant", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"),
        ),
    )
}


def build_provider(
    name: str, api_key: str, model: str, client: httpx2.AsyncClient | None = None
) -> LLMProvider:
    spec = PROVIDERS.get(name)
    if spec is None:
        raise ValueError(f"Unknown AI provider: {name!r}")
    if spec.kind == "anthropic":
        return AnthropicProvider(api_key, model, client=client, base_url=spec.base_url)
    return OpenAICompatProvider(spec.base_url, api_key, model, client=client, token_param=spec.token_param)
