"""Thin Groq wrapper that returns validated Pydantic objects."""
from __future__ import annotations

import asyncio
import time
from datetime import date
from typing import TypeVar

import groq
from groq import AsyncGroq
from pydantic import BaseModel, ValidationError

from . import prompts
from .config import settings
from .privacy import resume_for_evaluation
from .schemas import CandidateEvaluation, JobDescription, Resume

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


_client: AsyncGroq | None = None


def client() -> AsyncGroq:
    global _client
    if not settings.groq_api_key:
        raise LLMError("GROQ_API_KEY is not set. Add it to the .env file and restart.", 500)
    if _client is None:
        _client = AsyncGroq(api_key=settings.groq_api_key, max_retries=3, timeout=90)
    return _client


_throttle_lock = asyncio.Lock()
_last_call = 0.0


async def _throttle() -> None:
    """Space Groq calls at least REQUEST_DELAY_SECONDS apart, across all requests and tasks."""
    global _last_call
    async with _throttle_lock:
        wait = settings.request_delay_seconds - (time.monotonic() - _last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call = time.monotonic()


def _is_reasoning_model() -> bool:
    return settings.model.startswith("openai/gpt-oss")


async def structured(system: str, user: str, model_cls: type[T], *, temperature: float = 0.1,
                     max_tokens: int = 8192, reasoning_effort: str = "low",
                     repair_attempts: int = 1) -> T:
    """Call Groq in JSON mode and validate the reply; on a schema error, ask the model to fix it."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    # gpt-oss models reason before answering. Their reasoning tokens count toward the
    # completion limit, so set the effort per task and keep the reasoning out of `content`.
    extra = {"reasoning_effort": reasoning_effort, "include_reasoning": False} if _is_reasoning_model() else {}
    last_error = ""
    for _ in range(repair_attempts + 1):
        await _throttle()
        try:
            resp = await client().chat.completions.create(
                model=settings.model,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=temperature,
                max_completion_tokens=max_tokens,
                **extra,
            )
        except groq.RateLimitError as e:
            raise LLMError("Groq rate limit reached. Wait a moment and retry.", 429) from e
        except groq.AuthenticationError as e:
            raise LLMError("Groq rejected the API key. Check GROQ_API_KEY.", 401) from e
        except groq.APIStatusError as e:
            raise LLMError(f"Groq API error ({e.status_code}): {e.message}", 502) from e
        except groq.APIConnectionError as e:
            raise LLMError("Could not reach Groq. Check your internet connection.", 503) from e

        choice = resp.choices[0]
        content = choice.message.content or ""
        if choice.finish_reason == "length":
            last_error = "Output was cut off at the token limit; return a more concise JSON object."
            messages += [{"role": "user", "content": prompts.REPAIR.format(errors=last_error)}]
            continue
        try:
            return model_cls.model_validate_json(content)
        except ValidationError as e:
            last_error = str(e)
            messages += [
                {"role": "assistant", "content": content},
                {"role": "user", "content": prompts.REPAIR.format(errors=last_error[:2000])},
            ]
    raise LLMError(f"The model returned invalid JSON after a repair attempt: {last_error[:300]}")


# ---------------------------------------------------------------- pipelines
async def parse_job(text: str) -> JobDescription:
    return await structured(prompts.JOB_SYSTEM, prompts.job_user(text), JobDescription)


async def parse_resume(text: str) -> Resume:
    system = prompts.RESUME_SYSTEM.replace("{today}", date.today().strftime("%B %Y"))
    return await structured(system, prompts.resume_user(text), Resume, max_tokens=12000)


async def evaluate(job: JobDescription, resume: Resume, redacted_text: str) -> CandidateEvaluation:
    """Judge fit. Receives no name or contact details: see privacy.py."""
    return await structured(
        prompts.EVAL_SYSTEM,
        prompts.eval_user(job.model_dump_json(indent=1), resume_for_evaluation(resume), redacted_text),
        CandidateEvaluation,
        temperature=0.2,
        max_tokens=12000,
        reasoning_effort="medium",  # judging fit benefits from more thinking than extraction
    )
