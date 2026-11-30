import json
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.ai import prompts
from app.ai.base import (
    AIUnavailableError,
    FailureAnalysisResult,
    SanitisedExchange,
    SanitisedFailure,
    TestGenerationResult,
)
from app.ai.parsing import parse_generation, parse_result, strip_code_fence

logger = logging.getLogger("testpilot")

WHO = "The AI"
MAX_ANSWER_BYTES = 200_000


def describe_server(base_url: str) -> str:
    parts = urlsplit(base_url)
    return parts.netloc.rsplit("@", 1)[-1] or base_url


def map_status(status: int, body: str, model: str, server: str) -> AIUnavailableError:
    text = body.lower()
    if status == 429:
        if "quota" in text or "billing" in text or "credit" in text:
            return AIUnavailableError("quota_exhausted", f"Your AI provider ({server}) says the quota or credit is used up. "
                                      "Manual testing still works, and you can switch to Mock AI meanwhile.")
        return AIUnavailableError("rate_limited", f"Your AI provider ({server}) is rate limiting requests. Wait a minute and try again.")
    if status in (401, 403):
        return AIUnavailableError("not_configured", f"{server} rejected the API key. Check OPENAI_COMPAT_API_KEY in .env and restart the backend.")
    if status == 404:
        return AIUnavailableError("not_configured", f"{server} doesn't know the model {model} or the address is wrong. "
                                  "Check OPENAI_COMPAT_MODEL and OPENAI_COMPAT_BASE_URL in .env.")
    if status >= 500:
        return AIUnavailableError("unavailable", f"Your AI provider ({server}) is having problems. Try again in a few minutes.")
    return AIUnavailableError("unavailable", f"{server} refused the request (error {status}).")


class OpenAICompatibleProvider:
    name = "openai_compatible"
    is_mock = False

    def __init__(self, base_url: str, api_key: str | None, model: str, timeout_seconds: float, temperature: float,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature
        self.server = describe_server(self.base_url)
        self._api_key = api_key
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self._transport, timeout=self.timeout_seconds, follow_redirects=False, trust_env=False)

    async def _send(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with self._client() as client:
                response = await client.request(method, f"{self.base_url}{path}", headers=self._headers(), json=payload)
        except httpx.TimeoutException:
            raise AIUnavailableError("timeout", f"{self.server} didn't answer within {self.timeout_seconds:g} s. Try again.") from None
        except httpx.HTTPError:
            raise AIUnavailableError("unavailable", f"Couldn't reach the AI at {self.server}. Check that it's running and "
                                     "OPENAI_COMPAT_BASE_URL is right.") from None
        if response.status_code >= 400:
            logger.warning("AI provider error %s from %s", response.status_code, self.server)
            raise map_status(response.status_code, response.text[:2000], self.model, self.server)
        if len(response.content) > MAX_ANSWER_BYTES:
            raise AIUnavailableError("invalid_output", f"{WHO}'s answer was too long, so it was discarded.")
        try:
            data = response.json()
        except ValueError:
            raise AIUnavailableError("invalid_output", f"{WHO}'s answer wasn't valid JSON, so it was discarded.") from None
        return data if isinstance(data, dict) else {}

    async def _ask(self, prompt: str, schema: dict[str, Any], max_tokens: int) -> str | None:
        system = (f"{prompts.SYSTEM_INSTRUCTION}\n\nAnswer with a single JSON object that matches this JSON schema:\n"
                  f"{json.dumps(schema)}")
        data = await self._send("POST", "/chat/completions", {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        })
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return None
        return strip_code_fence(content) if isinstance(content, str) else None

    async def generate_tests(self, exchange: SanitisedExchange, documentation: str | None = None) -> TestGenerationResult:
        text = await self._ask(prompts.generation_prompt(exchange, documentation), prompts.GENERATION_SCHEMA, 4096)
        return parse_generation(text, WHO)

    async def analyse_failure(self, failure: SanitisedFailure) -> FailureAnalysisResult:
        text = await self._ask(prompts.analysis_prompt(failure), prompts.ANALYSIS_SCHEMA, 1024)
        return parse_result(text, FailureAnalysisResult, WHO)

    async def check(self) -> None:
        await self._send("GET", "/models")
