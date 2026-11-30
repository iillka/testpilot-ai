import json
import logging
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.base import MAX_GENERATED_TESTS, AIUnavailableError, GeneratedTest, TestGenerationResult

logger = logging.getLogger("testpilot")
Result = TypeVar("Result", bound=BaseModel)

FENCE = re.compile(r"^\s*```(?:json)?\s*\n(?P<body>[\s\S]*?)\n?\s*```\s*$")


def strip_code_fence(text: str) -> str:
    match = FENCE.match(text)
    return match.group("body") if match else text


def drop_empty_rule_fields(data: Any) -> Any:
    if not isinstance(data, dict) or not isinstance(data.get("tests"), list):
        return data
    for test in data["tests"]:
        if isinstance(test, dict) and isinstance(test.get("assertions"), list):
            test["assertions"] = [
                {k: v for k, v in rule.items() if k == "expected" or v not in ({}, [], "")} if isinstance(rule, dict) else rule
                for rule in test["assertions"]
            ]
    return data


def _empty(who: str) -> AIUnavailableError:
    return AIUnavailableError("invalid_output", f"{who} returned an empty answer (it may have been blocked by its safety filters).")


def _invalid(who: str) -> AIUnavailableError:
    return AIUnavailableError("invalid_output", f"{who}'s answer didn't match the expected format, so it was discarded. Try again.")


def parse_result(text: str | None, model: type[Result], who: str = "Gemini") -> Result:
    if not text:
        raise _empty(who)
    try:
        return model.model_validate(drop_empty_rule_fields(json.loads(text)))
    except (ValueError, ValidationError):
        raise _invalid(who) from None


def parse_generation(text: str | None, who: str = "Gemini") -> TestGenerationResult:
    if not text:
        raise _empty(who)
    try:
        data = drop_empty_rule_fields(json.loads(text))
    except ValueError:
        raise _invalid(who) from None
    if not isinstance(data, dict) or set(data) != {"tests"} or not isinstance(data["tests"], list):
        raise _invalid(who)
    proposals = data["tests"]
    if not proposals or len(proposals) > MAX_GENERATED_TESTS:
        raise _invalid(who)
    valid: list[GeneratedTest] = []
    for proposal in proposals:
        try:
            valid.append(GeneratedTest.model_validate(proposal))
        except ValidationError:
            continue
    if not valid:
        raise _invalid(who)
    discarded = len(proposals) - len(valid)
    if discarded:
        logger.info("Discarded %d of %d AI test proposals that failed validation", discarded, len(proposals))
    return TestGenerationResult(tests=valid, discarded=discarded)
