import json

import httpx2  # the HTTP library the official anthropic and openai SDKs are built on
import pytest

from app.llm.base import ProviderAuthError, ProviderError, ProviderRateLimited
from app.llm.registry import PROVIDERS, build_provider

KEY = "sk-secret-key-1234567890"
MESSAGES = [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}, {"role": "user", "content": "bye"}]


def http(handler):
    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))


def openai_reply(text="answer", finish="stop"):
    """A chat completion shaped like the one in OpenAI's API reference."""
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-1", "object": "chat.completion", "created": 1, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        },
    )


def anthropic_reply(blocks=None, stop="end_turn"):
    """A message shaped like the one in Anthropic's Messages API reference."""
    if blocks is None:
        blocks = [{"type": "text", "text": "an"}, {"type": "text", "text": "swer"}]
    return httpx2.Response(
        200,
        json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
            "content": blocks, "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    )


@pytest.mark.parametrize(
    "name,url,token_param",
    [
        ("openai", "https://api.openai.com/v1/chat/completions", "max_completion_tokens"),
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "max_tokens"),
        ("deepseek", "https://api.deepseek.com/chat/completions", "max_tokens"),
        ("groq", "https://api.groq.com/openai/v1/chat/completions", "max_tokens"),
    ],
)
async def test_openai_compatible_request_shape(name, url, token_param):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return openai_reply()

    provider = build_provider(name, KEY, "some-model", client=http(handler))
    assert await provider.complete("be brief", MESSAGES, max_tokens=123) == "answer"
    assert seen["url"] == url
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["body"]["model"] == "some-model"
    assert seen["body"]["messages"] == [{"role": "system", "content": "be brief"}, *MESSAGES]
    assert seen["body"][token_param] == 123


async def test_anthropic_request_shape():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return anthropic_reply()

    provider = build_provider("anthropic", KEY, "claude-haiku-5-5", client=http(handler))
    assert await provider.complete("be brief", MESSAGES, max_tokens=77) == "answer"
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    # The official SDK sends the key as a bearer token, plus its own API version header.
    assert seen["headers"]["authorization"] == f"Bearer {KEY}"
    assert seen["headers"]["anthropic-version"]
    body = seen["body"]
    assert (body["model"], body["max_tokens"], body["system"], body["messages"]) == (
        "claude-haiku-5-5", 77, "be brief", MESSAGES,
    )
    # Current models think before answering and thinking counts against max_tokens: ask for little of it.
    assert body["output_config"] == {"effort": "low"}
    # Sampling settings are rejected by the newest API version, so they must never be sent.
    assert not {"temperature", "top_p", "top_k"} & set(body)


async def test_anthropic_models_without_effort_support_are_not_sent_it():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return anthropic_reply()

    provider = build_provider("anthropic", KEY, "claude-haiku-4-5", client=http(handler))
    await provider.complete("s", MESSAGES)
    assert "output_config" not in seen["body"]


@pytest.mark.parametrize("name", list(PROVIDERS))
@pytest.mark.parametrize(
    "status,error",
    [(401, ProviderAuthError), (403, ProviderAuthError), (429, ProviderRateLimited), (500, ProviderError), (400, ProviderError)],
)
async def test_http_errors_map_to_typed_errors_without_leaking_the_key(name, status, error):
    def handler(request):
        return httpx2.Response(status, text=f"Incorrect API key provided: {KEY}")

    provider = build_provider(name, KEY, "m", client=http(handler))
    with pytest.raises(error) as exc:
        await provider.complete("s", MESSAGES)
    assert type(exc.value) is error
    assert KEY not in str(exc.value)
    assert str(status) in str(exc.value)


@pytest.mark.parametrize("name", list(PROVIDERS))
async def test_error_bodies_in_the_providers_own_format_do_not_leak_the_key_either(name):
    body = {"error": {"message": f"Incorrect API key provided: {KEY}", "type": "invalid_request_error"}}
    if name == "anthropic":
        body = {"type": "error", "error": {"type": "authentication_error", "message": f"bad key {KEY}"}}

    provider = build_provider(name, KEY, "m", client=http(lambda request: httpx2.Response(401, json=body)))
    with pytest.raises(ProviderAuthError) as exc:
        await provider.complete("s", MESSAGES)
    assert KEY not in str(exc.value)


async def test_geminis_400_for_a_bad_key_is_reported_as_a_rejected_key():
    # Seen live: Gemini checks the key first and answers 400 (not 401) with this body.
    body = [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}]
    provider = build_provider("gemini", KEY, "m", client=http(lambda request: httpx2.Response(400, json=body)))
    with pytest.raises(ProviderAuthError) as exc:
        await provider.complete("s", MESSAGES)
    assert KEY not in str(exc.value)


async def test_an_ordinary_400_stays_a_plain_provider_error():
    body = {"error": {"message": "Unknown model: m", "type": "invalid_request_error"}}
    provider = build_provider("groq", KEY, "m", client=http(lambda request: httpx2.Response(400, json=body)))
    with pytest.raises(ProviderError) as exc:
        await provider.complete("s", MESSAGES)
    assert type(exc.value) is ProviderError


@pytest.mark.parametrize("name", list(PROVIDERS))
async def test_a_rate_limited_request_is_not_retried(name):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx2.Response(429, text="slow down")

    provider = build_provider(name, KEY, "m", client=http(handler))
    with pytest.raises(ProviderRateLimited):
        await provider.complete("s", MESSAGES)
    assert len(calls) == 1  # a chat message must not wait through hidden retries


@pytest.mark.parametrize("name", list(PROVIDERS))
async def test_network_failure_is_a_provider_error(name):
    def handler(request):
        raise httpx2.ConnectTimeout(f"timed out talking with key {KEY}", request=request)

    provider = build_provider(name, KEY, "m", client=http(handler))
    with pytest.raises(ProviderError) as exc:
        await provider.complete("s", MESSAGES)
    assert KEY not in str(exc.value)


@pytest.mark.parametrize("name", list(PROVIDERS))
@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, text="not json"),
        httpx2.Response(200, json={}),
        httpx2.Response(200, json={"choices": []}),
        httpx2.Response(200, json={"content": []}),
        httpx2.Response(200, json=[1, 2, 3]),
    ],
)
async def test_malformed_response_is_a_provider_error(name, response):
    provider = build_provider(name, KEY, "m", client=http(lambda request: response))
    with pytest.raises(ProviderError):
        await provider.complete("s", MESSAGES)


async def test_an_openai_style_reply_cut_off_before_any_text_says_so():
    provider = build_provider("groq", KEY, "m", client=http(lambda r: openai_reply(text=None, finish="length")))
    with pytest.raises(ProviderError, match="length"):
        await provider.complete("s", MESSAGES)


async def test_an_anthropic_reply_that_only_thought_before_the_limit_says_so():
    thinking_only = [{"type": "thinking", "thinking": "", "signature": "sig"}]
    provider = build_provider(
        "anthropic", KEY, "claude-haiku-5-5", client=http(lambda r: anthropic_reply(thinking_only, stop="max_tokens"))
    )
    with pytest.raises(ProviderError, match="length"):
        await provider.complete("s", MESSAGES)


async def test_anthropic_text_comes_only_from_text_blocks():
    blocks = [
        {"type": "thinking", "thinking": "private reasoning", "signature": "sig"},
        {"type": "text", "text": "the answer"},
    ]
    provider = build_provider("anthropic", KEY, "claude-haiku-5-5", client=http(lambda r: anthropic_reply(blocks)))
    assert await provider.complete("s", MESSAGES) == "the answer"


@pytest.mark.parametrize("name", list(PROVIDERS))
async def test_a_client_we_were_given_is_left_open(name):
    client = http(lambda request: anthropic_reply() if name == "anthropic" else openai_reply())
    provider = build_provider(name, KEY, "m", client=client)
    await provider.complete("s", MESSAGES)
    await provider.complete("s", MESSAGES)  # second call still works
    assert not client.is_closed
    await client.aclose()


def test_registry_has_five_providers_with_fixed_urls():
    assert set(PROVIDERS) == {"openai", "gemini", "anthropic", "deepseek", "groq"}
    assert PROVIDERS["anthropic"].kind == "anthropic"
    assert PROVIDERS["gemini"].base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert all(spec.suggested_models for spec in PROVIDERS.values())
    assert all(spec.base_url.startswith("https://") for spec in PROVIDERS.values())


def test_unknown_provider_is_a_value_error():
    with pytest.raises(ValueError):
        build_provider("example", KEY, "m")
