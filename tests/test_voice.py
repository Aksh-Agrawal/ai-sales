import asyncio
import json

import httpx
import pytest

from backend.commerce import BusinessError
from backend.sales_reply import catalog_category, spoken_reply
from backend import voice
from backend.voice import FISH_URL, SARVAM_URL, audio_chunks, synthesize


def test_catalog_routing_preserves_feature_and_quantity_questions_for_the_model():
    options = ["Keyboards", "Monitors"]
    assert catalog_category("What types of keyboards do you have?", options) == "Keyboards"
    assert catalog_category("I want to buy keyboards.", options) == "Keyboards"
    assert catalog_category("I'm looking for a display, please.", options) == "Monitors"
    assert catalog_category("I'd like to buy some keyboards.", options) == "Keyboards"
    assert catalog_category("Which mechanical keyboards do you have?", options) is None
    assert catalog_category("Can you quote 30 units of the wired keyboard?", options) is None
    assert catalog_category("I want to buy 30 keyboards.", options) is None
    assert catalog_category("I want to buy keyboards and monitors.", options) is None


def test_spoken_reply_keeps_a_brief_summary_for_verbose_text():
    answer = "I have the Nova Keyboard for INR 850.00. " + (
        "See the full description and technical details in the product catalog. " * 15
    )
    speech = spoken_reply(answer)
    assert speech.startswith("I have the Nova Keyboard for 850 rupees.")
    assert speech.endswith("I’ve put the details on screen.")
    assert len(speech.split()) < 48


@pytest.mark.parametrize(("status", "detail"), [
    (200, None), (401, "rejected the API key"), (403, "denied access"), (404, "selected voice"),
    (402, "billing or quota"), (429, "rate limit"),
])
def test_fish_request_uses_the_free_model_and_configured_voice(monkeypatch, status, detail):
    monkeypatch.setenv("VOICE_PROVIDER", "fish")
    monkeypatch.setenv("FISH_API_KEY", "test-key")
    monkeypatch.setenv("FISH_VOICE_ID", "test-voice")
    attempts = 0

    async def transport(request):
        nonlocal attempts
        attempts += 1
        assert str(request.url) == FISH_URL
        assert request.headers["model"] == "s3-pro-free"
        assert request.headers["authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload == {"text": "Hello", "reference_id": "test-voice", "format": "mp3"}
        return httpx.Response(status, content=b"sample", headers={"Content-Type": "audio/mpeg"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            if detail is None:
                assert await synthesize("Hello", client=client) == b"sample"
            else:
                with pytest.raises(BusinessError, match=detail):
                    await synthesize("Hello", client=client)

    asyncio.run(exercise())
    assert attempts == 1


@pytest.mark.parametrize(("first_status", "second_status"), [(502, 200), (503, 200), (504, 200), (502, 502)])
def test_fish_retries_gateway_errors_once(monkeypatch, first_status, second_status):
    monkeypatch.setenv("VOICE_PROVIDER", "fish")
    monkeypatch.setenv("FISH_API_KEY", "test-key")
    monkeypatch.setenv("FISH_VOICE_ID", "test-voice")
    monkeypatch.setattr(voice, "RETRY_DELAY", 0)
    responses = iter((first_status, second_status))
    requests = []

    async def transport(request):
        requests.append(request.content)
        return httpx.Response(next(responses), content=b"sample", headers={"Content-Type": "audio/mpeg"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            if second_status == 200:
                assert await synthesize("Hello", client=client) == b"sample"
            else:
                with pytest.raises(BusinessError, match="after retrying"):
                    await synthesize("Hello", client=client)

    asyncio.run(exercise())
    assert len(requests) == 2
    assert requests[0] == requests[1]


def test_fish_audio_is_forwarded_before_the_rest_is_generated(monkeypatch):
    monkeypatch.setenv("VOICE_PROVIDER", "fish")
    monkeypatch.setenv("FISH_API_KEY", "test-key")
    monkeypatch.setenv("FISH_VOICE_ID", "test-voice")

    async def exercise():
        remainder_ready = asyncio.Event()
        closed = asyncio.Event()

        class ProviderStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b"first"
                await remainder_ready.wait()
                yield b"rest"

            async def aclose(self):
                closed.set()

        transport = httpx.MockTransport(lambda _: httpx.Response(
            200, headers={"Content-Type": "audio/mpeg"}, stream=ProviderStream(),
        ))
        async with httpx.AsyncClient(transport=transport) as client:
            chunks = audio_chunks("Hello", client=client)
            try:
                assert await asyncio.wait_for(anext(chunks), timeout=0.5) == b"first"
                assert not closed.is_set()
                remainder_ready.set()
                assert await anext(chunks) == b"rest"
            finally:
                await chunks.aclose()
            assert closed.is_set()

    asyncio.run(exercise())


@pytest.mark.parametrize(("model", "language", "speaker", "locale", "status"), [
    ("", "en-US", "simran_en_customer", "en-IN", 200),
    ("bulbul:v3", "hi-IN", "shubh", "hi-IN", 200),
    ("", "hi-IN", "simran_en_customer", "hi-IN", 403),
])
def test_sarvam_uses_authenticated_mp3_stream(monkeypatch, model, language, speaker, locale, status):
    monkeypatch.setenv("VOICE_PROVIDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "test-sarvam-key")
    monkeypatch.setenv("SARVAM_TTS_MODEL", model)
    monkeypatch.delenv("SARVAM_SPEAKER", raising=False)
    monkeypatch.delenv("SARVAM_LANGUAGE_CODE", raising=False)

    async def transport(request):
        assert str(request.url) == SARVAM_URL
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        assert "authorization" not in request.headers
        assert json.loads(request.content) == {
            "text": "Hello", "language_code": locale, "model": model or "bulbul:v4-flash",
            "speaker": speaker, "output_audio_codec": "mp3",
        }
        return httpx.Response(status, content=b"sample", headers={"Content-Type": "audio/mpeg"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            if status == 200:
                assert await synthesize("Hello", client=client, language=language) == b"sample"
            else:
                with pytest.raises(BusinessError, match="Sarvam rejected the API key"):
                    await synthesize("Hello", client=client, language=language)

    asyncio.run(exercise())


def test_sarvam_missing_key_reports_configuration_error(monkeypatch):
    monkeypatch.setenv("VOICE_PROVIDER", "sarvam")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(BusinessError, match="SARVAM_API_KEY"):
        asyncio.run(synthesize("Hello"))
