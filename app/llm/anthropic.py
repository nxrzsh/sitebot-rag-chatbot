import re

import anthropic
import httpx2

from app.llm.base import (
    MAX_RETRIES,
    TIMEOUT_SECONDS,
    cut_off,
    error_for_status,
    network_error,
    no_text,
    unexpected_shape,
)

# Newer models think before they answer, and that thinking counts against max_tokens. A short
# chat answer can be eaten whole, so ask for the least thinking. Older models either do not think
# unless asked, or reject the setting, so only these are sent it.
_THINKS_BY_DEFAULT = re.compile(r"^claude-(opus|sonnet|haiku)-5(-\d+)?$")


class AnthropicProvider:
    """Claude through the official `anthropic` SDK (Messages API).

    The key and base URL are always passed in explicitly: left out, the SDK would read them (and a
    sign-in profile) from the server's environment, and our provider addresses are fixed in code.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        client: httpx2.AsyncClient | None = None,
        base_url: str = "https://api.anthropic.com",
    ):
        self._api_key = api_key
        self._model = model
        self._http = client  # tests pass a fake transport here; None means the SDK makes its own
        self._base_url = base_url

    async def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 600) -> str:
        sdk = anthropic.AsyncAnthropic(
            api_key=self._api_key,
            base_url=self._base_url,
            timeout=TIMEOUT_SECONDS,
            max_retries=MAX_RETRIES,
            http_client=self._http,
        )
        params: dict = {"model": self._model, "max_tokens": max_tokens, "system": system, "messages": messages}
        if _THINKS_BY_DEFAULT.match(self._model):
            params["output_config"] = {"effort": "low"}
        try:
            message = await sdk.messages.create(**params)
        except anthropic.APIStatusError as exc:
            raise error_for_status(exc.status_code, exc.body) from None
        except anthropic.APIConnectionError:  # includes timeouts
            raise network_error() from None
        except anthropic.AnthropicError:
            raise unexpected_shape() from None
        finally:
            if self._http is None:
                await sdk.close()

        try:
            text = "".join(block.text for block in message.content if block.type == "text")
            stop_reason = message.stop_reason
        except (AttributeError, TypeError):
            raise unexpected_shape() from None
        if not text:
            raise cut_off() if stop_reason == "max_tokens" else no_text()
        return text
