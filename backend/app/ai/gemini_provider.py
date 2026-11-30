import asyncio
import logging
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from app.ai import prompts
from app.ai.base import (
    AIUnavailableError,
    FailureAnalysisResult,
    SanitisedExchange,
    SanitisedFailure,
    TestGenerationResult,
)
from app.ai.parsing import parse_generation, parse_result

logger = logging.getLogger("testpilot")


def map_api_error(exc: errors.APIError, model: str) -> AIUnavailableError:
    code = exc.code or 0
    text = f"{exc.status or ''} {exc.message or ''}".lower()
    if code == 429:
        if "per day" in text or "perday" in text or "daily" in text:
            return AIUnavailableError("quota_exhausted", "Today's free Gemini quota is used up. It resets at midnight Pacific time. "
                                      "Manual testing still works, and you can switch to Mock AI meanwhile.")
        return AIUnavailableError("rate_limited", "Gemini's free tier allows only a few requests per minute. Wait a minute and try again.")
    if code in (401, 403) or "api key not valid" in text or "api_key_invalid" in text or "permission" in text:
        return AIUnavailableError("not_configured", "Gemini rejected the API key. Check GEMINI_API_KEY in .env and restart the backend.")
    if "location" in text and "not supported" in text:
        return AIUnavailableError("unavailable", "Gemini's free tier isn't available from this location.")
    if code == 404:
        return AIUnavailableError("not_configured", f"The model {model} isn't available for this key. Check GEMINI_MODEL in .env.")
    if code >= 500:
        return AIUnavailableError("unavailable", "Gemini is temporarily unavailable. Try again in a few minutes.")
    return AIUnavailableError("unavailable", f"Gemini refused the request (error {code}).")


class GeminiProvider:
    name = "gemini"
    is_mock = False

    def __init__(self, api_key: str, model: str, timeout_seconds: float, temperature: float, client: Any | None = None) -> None:
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=int(timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    async def _ask(self, prompt: str, schema: dict[str, Any], max_output_tokens: int) -> str | None:
        config = types.GenerateContentConfig(
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_json_schema=schema,
            temperature=self.temperature,
            max_output_tokens=max_output_tokens,
        )
        try:
            async with asyncio.timeout(self.timeout_seconds + 5):
                response = await self._client.aio.models.generate_content(model=self.model, contents=prompt, config=config)
        except (TimeoutError, httpx.TimeoutException):
            raise AIUnavailableError("timeout", f"Gemini didn't answer within {self.timeout_seconds:g} s. Try again.") from None
        except errors.APIError as exc:
            logger.warning("Gemini API error %s (%s)", exc.code, exc.status)
            raise map_api_error(exc, self.model) from None
        except httpx.HTTPError:
            raise AIUnavailableError("unavailable", "Couldn't reach Gemini. Check your internet connection.") from None
        try:
            return response.text
        except (ValueError, AttributeError):
            return None

    async def generate_tests(self, exchange: SanitisedExchange, documentation: str | None = None) -> TestGenerationResult:
        text = await self._ask(prompts.generation_prompt(exchange, documentation), prompts.GENERATION_SCHEMA, 4096)
        return parse_generation(text)

    async def analyse_failure(self, failure: SanitisedFailure) -> FailureAnalysisResult:
        text = await self._ask(prompts.analysis_prompt(failure), prompts.ANALYSIS_SCHEMA, 1024)
        return parse_result(text, FailureAnalysisResult)

    async def check(self) -> None:
        try:
            async with asyncio.timeout(self.timeout_seconds):
                await self._client.aio.models.get(model=self.model)
        except (TimeoutError, httpx.TimeoutException):
            raise AIUnavailableError("timeout", "Gemini didn't answer in time.") from None
        except errors.APIError as exc:
            logger.warning("Gemini check error %s (%s)", exc.code, exc.status)
            raise map_api_error(exc, self.model) from None
        except httpx.HTTPError:
            raise AIUnavailableError("unavailable", "Couldn't reach Gemini. Check your internet connection.") from None
