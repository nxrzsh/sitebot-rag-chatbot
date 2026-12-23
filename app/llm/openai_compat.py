import httpx2
import openai

from app.llm.base import MAX_RETRIES, TIMEOUT_SECONDS, cut_off, error_for_status, network_error, unexpected_shape


class OpenAICompatProvider:
    """Chat completions through the official `openai` SDK, for OpenAI itself and for Gemini, DeepSeek
    and Groq, which each document using that SDK with their own base URL.

    The key and base URL are always passed in explicitly: left out, the SDK would read them from the
    server's environment, and our provider addresses are fixed in code.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        client: httpx2.AsyncClient | None = None,
        token_param: str = "max_tokens",
    ):
        self._base_url = base_url
        self._api_key = api_key
        self._model = model
        self._http = client  # tests pass a fake transport here; None means the SDK makes its own
        self._token_param = token_param

    async def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 600) -> str:
        sdk = openai.AsyncOpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
            timeout=TIMEOUT_SECONDS,
            max_retries=MAX_RETRIES,
            http_client=self._http,
        )
        params: dict = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, *messages],
            self._token_param: max_tokens,
        }
        try:
            completion = await sdk.chat.completions.create(**params)
        except openai.APIStatusError as exc:
            raise error_for_status(exc.status_code, exc.body) from None
        except openai.APIConnectionError:  # includes timeouts
            raise network_error() from None
        except openai.OpenAIError:
            raise unexpected_shape() from None
        finally:
            if self._http is None:
                await sdk.close()

        try:
            choice = completion.choices[0]
            text = choice.message.content
            finish_reason = choice.finish_reason
        except (AttributeError, IndexError, TypeError):
            raise unexpected_shape() from None
        if not text and finish_reason == "length":
            raise cut_off()
        return text or ""
