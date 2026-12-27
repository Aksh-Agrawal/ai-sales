import asyncio
import json
import os
from contextlib import asynccontextmanager

import httpx

from .commerce import BusinessError

DEFAULT_MODELS = {
    "ollama": "qwen3:4b",
    "groq": "openai/gpt-oss-20b",
    "gemini": "gemini-3.5-flash-lite",
}
RETRYABLE_STATUSES = {429, 502, 503, 504}


class ProviderError(BusinessError):
    def __init__(self, message):
        super().__init__(message, 503)


def gemini_payload(history, tools):
    instructions = []
    contents = []
    for message in history:
        role = message["role"]
        if role == "system":
            instructions.append({"text": message["content"]})
        elif role == "assistant" and not contents:
            instructions.append({"text": f"You already greeted the caller: {message['content']}"})
        elif role == "tool":
            if not contents or "functionResponse" not in contents[-1]["parts"][0]:
                contents.append({"role": "user", "parts": []})
            contents[-1]["parts"].append(message["gemini_part"])
        elif "gemini_content" in message:
            contents.append(message["gemini_content"])
        else:
            contents.append({"role": "model" if role == "assistant" else "user", "parts": [{"text": message["content"]}]})

    payload = {"contents": contents}
    if instructions:
        payload["systemInstruction"] = {"parts": instructions}
    if tools:
        payload["tools"] = [{"functionDeclarations": [
            {"name": function["name"], "description": function["description"],
             "parametersJsonSchema": function["parameters"]}
            for function in (tool["function"] for tool in tools)
        ]}]
    return payload


class Provider:
    def __init__(self):
        self.client = None
        self.gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        self.name = os.getenv("LLM_PROVIDER", "auto").strip().lower()
        if self.name == "auto":
            self.name = "gemini" if self.gemini_key else "groq" if os.getenv("GROQ_API_KEY") else "ollama"
        self.model = (os.getenv("LLM_MODEL") or "").strip() or DEFAULT_MODELS.get(self.name, "")
        self.ollama = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")

    @asynccontextmanager
    async def connection(self):
        if self.client is not None:
            yield self.client
            return
        async with httpx.AsyncClient(trust_env=False) as client:
            yield client

    def configuration(self):
        if self.name == "ollama":
            return self.ollama, {}
        if self.name == "groq":
            key = os.getenv("GROQ_API_KEY")
            if not key:
                raise ProviderError("Set GROQ_API_KEY on the backend or switch to Ollama")
            return "https://api.groq.com/openai/v1", {"Authorization": f"Bearer {key}"}
        if self.name == "gemini":
            if not self.gemini_key:
                raise ProviderError("Set GEMINI_API_KEY on the backend to use Gemini")
            return "https://generativelanguage.googleapis.com/v1beta", {"x-goog-api-key": self.gemini_key}
        raise ProviderError("LLM_PROVIDER must be auto, gemini, ollama or groq")

    def verify(self, response):
        if response.status_code == 429:
            raise ProviderError("The configured model provider is rate limited")
        if response.status_code == 404:
            guidance = "Check LLM_MODEL and pull the model in Ollama." if self.name == "ollama" else "Check LLM_MODEL and model access with your provider."
            raise ProviderError(f"Model {self.model} is unavailable. {guidance}")
        if response.status_code in {401, 403} and self.name in {"groq", "gemini"}:
            label = "Gemini" if self.name == "gemini" else "Groq"
            raise ProviderError(f"{label} rejected this request. Check the API key and model access.")
        if response.status_code in RETRYABLE_STATUSES:
            raise ProviderError(f"The model service is temporarily unavailable (HTTP {response.status_code})")
        if response.is_error:
            raise ProviderError(f"Model provider returned HTTP {response.status_code}. Check provider configuration and model tool support.")

    async def health(self):
        info = {"provider": self.name, "model": self.model}
        try:
            base, headers = self.configuration()
            route = {"ollama": "/api/tags", "gemini": f"/models/{self.model}"}.get(self.name, "/models")
            async with self.connection() as client:
                response = await client.get(base + route, headers=headers, timeout=3)
            self.verify(response)
            payload = response.json()
            if self.name == "gemini":
                if "generateContent" not in payload.get("supportedGenerationMethods", []):
                    raise BusinessError(f"Model {self.model} does not support Gemini text generation", 503)
                return info | {"connected": True}
            key, field = ("models", "name") if self.name == "ollama" else ("data", "id")
            names = {entry.get(field) for entry in payload.get(key, [])}
            alias = self.model + ":latest" if ":" not in self.model else self.model
            if self.model not in names and (self.name != "ollama" or alias not in names):
                raise BusinessError(f"Model {self.model} is unavailable from {self.name}", 503)
            return info | {"connected": True}
        except (BusinessError, httpx.HTTPError, ValueError) as exc:
            message = str(exc) if isinstance(exc, BusinessError) else "Model provider is unreachable"
            return info | {"connected": False, "message": message}

    async def chat(self, history, tools):
        base, headers = self.configuration()
        payload = {"model": self.model, "messages": history, "stream": False}
        if tools:
            payload["tools"] = tools
        if self.name == "ollama":
            payload |= {"options": {"temperature": 0.2, "num_ctx": 16384}, "think": False}
            route = "/api/chat"
        elif self.name == "gemini":
            route = f"/models/{self.model}:generateContent"
            payload = gemini_payload(history, tools)
        else:
            payload["temperature"] = 0.2
            if self.model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}:
                payload["include_reasoning"] = False
            route = "/chat/completions"
        try:
            reply_timeout = {"ollama": 150, "gemini": 20}.get(self.name, 15)
            async with self.connection() as client:
                response = await self.request_chat(client, base + route, headers, payload, httpx.Timeout(reply_timeout, connect=5))
            self.verify(response)
            data = response.json()
            if self.name == "gemini":
                content = data["candidates"][0]["content"]
                parts = content["parts"]
                calls = [part["functionCall"] for part in parts if "functionCall" in part]
                return {
                    "role": "assistant", "gemini_content": content,
                    "content": "".join(part.get("text", "") for part in parts if not part.get("thought")),
                    "tool_calls": [
                        {"id": call.get("id"), "function": {"name": call["name"], "arguments": call.get("args", {})}}
                        for call in calls
                    ],
                }
            raw = data["message"] if self.name == "ollama" else data["choices"][0]["message"]
            return {"role": "assistant", "content": raw.get("content") or "", **(
                {"tool_calls": raw["tool_calls"]} if raw.get("tool_calls") else {}
            )}
        except httpx.TimeoutException as exc:
            raise ProviderError("The model provider timed out while generating a reply") from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError("Model provider is unreachable or returned an invalid response") from exc

    @staticmethod
    async def request_chat(client, url, headers, payload, timeout):
        for attempt in range(2):
            try:
                response = await client.post(url, headers=headers, json=payload, timeout=timeout)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError):
                if attempt:
                    raise
                await asyncio.sleep(0.35)
                continue
            if attempt or response.status_code not in RETRYABLE_STATUSES:
                return response
            try:
                delay = float(response.headers.get("Retry-After", "0.35"))
            except ValueError:
                return response
            if not 0 <= delay <= 1 or (response.status_code == 429 and "Retry-After" not in response.headers):
                return response
            await asyncio.sleep(delay)

    def tool_message(self, call, name, result):
        if self.name == "gemini":
            response = {"name": name, "response": result}
            if call.get("id"):
                response["id"] = call["id"]
            return {"role": "tool", "gemini_part": {"functionResponse": response}}
        message = {"role": "tool", "content": json.dumps(result, ensure_ascii=False)}
        if self.name == "ollama":
            return message | {"tool_name": name}
        return message | {"tool_call_id": call.get("id", "")}


provider = Provider()
