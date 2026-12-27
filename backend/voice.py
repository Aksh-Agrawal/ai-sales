import asyncio
import os
from contextlib import AsyncExitStack, asynccontextmanager

import httpx

from .commerce import BusinessError

FISH_URL = "https://api.fish.audio/v1/tts"
FISH_MODEL = "s3-pro-free"
SARVAM_URL = "https://api.sarvam.ai/text-to-speech/stream"
SARVAM_DEFAULT_MODEL = "bulbul:v4-flash"
SARVAM_SPEAKERS = {"bulbul:v4-flash": "simran_en_customer", "bulbul:v3": "shubh"}
SARVAM_LANGUAGES = {"hi-IN", "bn-IN", "ta-IN", "te-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "pa-IN", "od-IN", "en-IN"}
VOICE_SERVICES = {"fish": "Fish Audio", "sarvam": "Sarvam"}
MAX_AUDIO_BYTES = 2 * 1024 * 1024
AUDIO_TIMEOUT = 18
FIRST_AUDIO_TIMEOUT = 2.5
RETRY_DELAY = 0.45
RETRYABLE_STATUS = {502, 503, 504}


def voice_provider():
    configured = os.getenv("VOICE_PROVIDER", "").strip().lower()
    return configured if configured in VOICE_SERVICES else "browser"


def fish_request(text):
    key = os.getenv("FISH_API_KEY", "").strip()
    reference = os.getenv("FISH_VOICE_ID", "").strip()
    if not key or not reference:
        raise BusinessError("Set FISH_API_KEY and FISH_VOICE_ID to use Fish Audio", 503)
    headers = {"Authorization": f"Bearer {key}", "model": FISH_MODEL}
    payload = {"text": text, "reference_id": reference, "format": "mp3"}
    return FISH_URL, headers, payload


def sarvam_request(text, language):
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if not key:
        raise BusinessError("Set SARVAM_API_KEY in .env to use Sarvam", 503)
    model = os.getenv("SARVAM_TTS_MODEL", "").strip() or SARVAM_DEFAULT_MODEL
    if model not in SARVAM_SPEAKERS:
        raise BusinessError("Set SARVAM_TTS_MODEL to bulbul:v4-flash or bulbul:v3", 503)
    configured_language = os.getenv("SARVAM_LANGUAGE_CODE", "").strip()
    if configured_language and configured_language not in SARVAM_LANGUAGES:
        raise BusinessError("Set SARVAM_LANGUAGE_CODE to a supported language such as en-IN or hi-IN", 503)
    headers = {"api-subscription-key": key}
    payload = {
        "text": text,
        "language_code": configured_language or (language if language in SARVAM_LANGUAGES else "en-IN"),
        "model": model,
        "speaker": os.getenv("SARVAM_SPEAKER", "").strip() or SARVAM_SPEAKERS[model],
        "output_audio_codec": "mp3",
    }
    return SARVAM_URL, headers, payload


async def synthesize(text, client=None, *, language="en-IN"):
    return b"".join([chunk async for chunk in audio_chunks(text, client, language=language)])


async def audio_chunks(text, client=None, *, language="en-IN"):
    provider = voice_provider()
    if provider == "browser":
        raise BusinessError("Cloud speech synthesis is not enabled", 503)
    service = VOICE_SERVICES[provider]
    request = sarvam_request(text, language) if provider == "sarvam" else fish_request(text)
    deadline = asyncio.get_running_loop().time() + AUDIO_TIMEOUT
    try:
        async with AsyncExitStack() as stack:
            async with asyncio.timeout_at(deadline):
                if client is None:
                    client = await stack.enter_async_context(
                        httpx.AsyncClient(timeout=httpx.Timeout(AUDIO_TIMEOUT, connect=4), trust_env=False)
                    )
                response = await stack.enter_async_context(open_audio_response(client, provider, request))
            chunks = response.aiter_bytes()
            total = 0
            while True:
                async with asyncio.timeout_at(deadline):
                    chunk = await anext(chunks, None)
                if chunk is None:
                    break
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_AUDIO_BYTES:
                    raise BusinessError(f"{service} returned more audio than expected", 503)
                yield chunk
            if not total:
                raise BusinessError(f"{service} returned empty audio", 503)
    except (TimeoutError, httpx.TimeoutException) as error:
        raise BusinessError(f"{service} timed out while preparing the reply", 503) from error
    except httpx.HTTPError as error:
        raise BusinessError(f"{service} is unreachable", 503) from error


@asynccontextmanager
async def open_audio_response(client, provider, request):
    url, headers, payload = request
    async with client.stream("POST", url, headers=headers, json=payload) as response:
        if response.status_code not in RETRYABLE_STATUS:
            validate_audio(response, provider)
            yield response
            return
    await asyncio.sleep(RETRY_DELAY)
    async with client.stream("POST", url, headers=headers, json=payload) as response:
        if response.status_code in RETRYABLE_STATUS:
            service = VOICE_SERVICES[provider]
            raise BusinessError(f"{service} is temporarily unavailable after retrying (HTTP {response.status_code})", 503)
        validate_audio(response, provider)
        yield response


def validate_audio(response, provider):
    status = response.status_code
    service = VOICE_SERVICES[provider]
    if provider == "sarvam":
        if status in {401, 403}:
            raise BusinessError(f"Sarvam rejected the API key or denied access ({status}). Check SARVAM_API_KEY in .env", 503)
        if status in {400, 422}:
            raise BusinessError(f"Sarvam rejected the request ({status}). Check the model, speaker and language settings", 503)
    else:
        if status == 401:
            raise BusinessError("Fish Audio rejected the API key (401). Check FISH_API_KEY in .env", 503)
        if status == 403:
            raise BusinessError("Fish Audio denied access (403). Check that your developer key can use the free model and selected voice", 503)
        if status == 404:
            raise BusinessError("Fish Audio could not find the selected voice (404). Check FISH_VOICE_ID in .env", 503)
    if status == 402:
        raise BusinessError(f"{service} reported a billing or quota restriction (402)", 503)
    if status == 429:
        raise BusinessError(f"{service}'s developer quota or rate limit was reached (429)", 503)
    if response.is_error:
        raise BusinessError(f"{service} couldn't synthesize the reply (HTTP {status})", 503)
    if not response.headers.get("content-type", "").startswith(("audio/", "application/octet-stream")):
        raise BusinessError(f"{service} returned an unexpected response", 503)
