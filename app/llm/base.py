"""What every AI provider adapter shares.

The adapters wrap the official `anthropic` and `openai` SDKs. Those SDKs build the requests and read the
replies; this module only holds the error types and the plain-English messages shown to an admin.
"""
from typing import Protocol

TIMEOUT_SECONDS = 30
# A chat message must not wait through hidden retries: a busy provider is reported straight away.
MAX_RETRIES = 0


class ProviderError(Exception):
    """The provider could not answer. Messages never contain the API key or the response body."""


class ProviderAuthError(ProviderError):
    """The provider rejected the API key."""


class ProviderRateLimited(ProviderError):
    """The provider asked us to slow down."""


class LLMProvider(Protocol):
    async def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 600) -> str: ...


def error_for_status(status: int, body: object = None) -> ProviderError:
    """Turn an HTTP error status into our error type.

    The text carries the status code only: the SDKs' own messages quote the provider's reply, and
    providers often echo the API key back in it. The body is read only to recognise one provider's
    habit, never quoted: Gemini checks the key first and answers a bad one with 400, not 401.
    """
    if status in (401, 403) or (status == 400 and "valid api key" in str(body).lower()):
        return ProviderAuthError(f"The AI provider rejected the API key (HTTP {status})")
    if status == 429:
        return ProviderRateLimited("The AI provider is rate limiting requests (HTTP 429)")
    return ProviderError(f"The AI provider returned an error (HTTP {status})")


def network_error() -> ProviderError:
    return ProviderError("Could not reach the AI provider (network error or timeout)")


def unexpected_shape() -> ProviderError:
    return ProviderError("The AI provider sent a response in an unexpected shape")


def no_text() -> ProviderError:
    return ProviderError("The AI provider sent a response with no text")


def cut_off() -> ProviderError:
    return ProviderError(
        "The AI model used up its answer length before writing any text. "
        "A model that thinks first may have spent it all thinking: pick a model that does not, or raise the limit."
    )
