import asyncio
import json

import httpx
import pytest

from backend.provider import Provider, ProviderError
from backend.sales_tools import tool_specs


def test_gemini_preserves_signed_tool_calls_and_returns_parallel_results(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    provider = Provider()
    signed_content = {"role": "model", "parts": [
        {"functionCall": {"id": "a", "name": "search_products", "args": {"query": "keyboard"}},
         "thoughtSignature": "signed-part"},
        {"functionCall": {"id": "b", "name": "check_inventory", "args": {"product_id": 101, "required_quantity": 23}}},
    ]}

    def gemini(request):
        assert request.headers["x-goog-api-key"] == "test-key"
        if request.method == "GET":
            assert request.url.path.endswith("/models/gemini-3.5-flash-lite")
            return httpx.Response(200, json={"supportedGenerationMethods": ["generateContent"]})

        assert request.url.path.endswith("/models/gemini-3.5-flash-lite:generateContent")
        payload = json.loads(request.content)
        first_message = {"role": "user", "parts": [{"text": "How much for 23 keyboards?"}]}
        if len(payload["contents"]) == 1:
            assert "Maya" in payload["systemInstruction"]["parts"][0]["text"]
            assert payload["contents"] == [first_message]
            assert any(tool["name"] == "calculate_quotation" and "parametersJsonSchema" in tool
                       for tool in payload["tools"][0]["functionDeclarations"])
            return httpx.Response(200, json={"candidates": [{"content": signed_content}]})

        assert payload["contents"] == [first_message, signed_content, {"role": "user", "parts": [
            {"functionResponse": {"id": "a", "name": "search_products", "response": {"match_count": 1}}},
            {"functionResponse": {"id": "b", "name": "check_inventory", "response": {"available_quantity": 150}}},
        ]}]
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
            {"text": "private", "thought": True}, {"text": "We have 150 in stock."},
        ]}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(gemini), **kwargs))

    async def exercise():
        assert (await provider.health())["connected"]
        history = [
            {"role": "system", "content": "You are Maya."},
            {"role": "assistant", "content": "Hello!"},
            {"role": "user", "content": "How much for 23 keyboards?"},
        ]
        tools = tool_specs(set())
        update = await provider.chat(history, tools)
        first, second = update["tool_calls"]
        assert second["function"]["arguments"]["required_quantity"] == 23
        history += [update, provider.tool_message(first, "search_products", {"match_count": 1}),
                    provider.tool_message(second, "check_inventory", {"available_quantity": 150})]
        assert (await provider.chat(history, tools))["content"] == "We have 150 in stock."

    asyncio.run(exercise())


@pytest.mark.parametrize(("status", "headers", "attempts"), [
    (503, {"Retry-After": "0"}, 2),
    (503, {"Retry-After": "60"}, 1),
    (429, {}, 1),
    (403, {}, 1),
])
def test_provider_retry_is_bounded(monkeypatch, status, headers, attempts):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    received = []

    def respond(request):
        received.append(request.content)
        if len(received) == 1:
            return httpx.Response(status, headers=headers)
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": "Ready"}]}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))

    async def exercise():
        history = [{"role": "user", "content": "Hello"}]
        if attempts == 1:
            with pytest.raises(ProviderError):
                await Provider().chat(history, [])
        else:
            assert (await Provider().chat(history, []))["content"] == "Ready"
            assert received[0] == received[1]
        assert len(received) == attempts

    asyncio.run(exercise())
