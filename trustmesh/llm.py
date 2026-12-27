"""The language model: two modes, recorded answers, and a hard limit on calls.

rules  no model at all. Each agent uses a small function instead.
live   asks a model. Every usable answer is saved in llm_cache/, so the same question is free
       the next time and needs no key.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from trustmesh import config

Answer = TypeVar("Answer", bound=BaseModel)


class ModelError(Exception):
    """The model could not be asked. The job ends with this message; it never falls back."""


@dataclass
class Usage:
    """How many answers this job took from the model, and how many from the recordings."""

    calls: int = 0
    replayed: int = 0


usage = Usage()


def start_counting() -> None:
    """Begin a new job with a full budget."""
    usage.calls = usage.replayed = 0


def ask(prompt: str, shape: type[Answer]) -> Answer | None:
    """Ask the model for JSON of a certain shape, or take the recorded answer.

    An answer of the wrong shape becomes None. The agent then has nothing to hand in and fails
    its checks, which is right: a bad model is bad work. Such an answer is not recorded, because
    then it would come back every time.
    """
    name = hashlib.sha256(f"{config.LLM_MODEL}\n{prompt}".encode()).hexdigest()[:32]
    recording = config.CACHE_FOLDER / f"{name}.json"
    is_recorded = recording.exists()
    if is_recorded:
        text = json.loads(recording.read_text(encoding="utf-8"))["answer"]
        usage.replayed += 1
    else:
        text = _call_model(prompt)
    try:
        answer = shape.model_validate_json(text)
    except ValidationError:
        return None
    if not is_recorded:
        entry = json.dumps({"model": config.LLM_MODEL, "prompt": prompt, "answer": text}, indent=2)
        recording.parent.mkdir(exist_ok=True)
        recording.write_text(entry + "\n", encoding="utf-8", newline="\n")
    return answer


def _call_model(prompt: str) -> str:
    """Send one question to any endpoint that speaks the OpenAI chat format.

    What goes wrong is shown to everybody as the reason why the job failed, so it must not name
    the address of the model.
    """
    if not config.LLM_BASE_URL:
        raise ModelError(
            "live mode has no recorded answer for this question, and LLM_BASE_URL is not set. "
            "Fill in .env, or use log 7 or 6, which are recorded"
        )
    if usage.calls >= config.MAX_MODEL_CALLS:
        raise ModelError(f"this job has used up its {config.MAX_MODEL_CALLS} model calls")
    usage.calls += 1
    question = {
        "model": config.LLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    if config.LLM_REASONING:
        question["reasoning_effort"] = config.LLM_REASONING
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"} if config.LLM_API_KEY else {}
    url = f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions"
    try:
        reply = httpx.post(url, json=question, headers=headers, timeout=config.ATTEMPT_SECONDS)
        reply.raise_for_status()
        return reply.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as error:
        raise ModelError(f"the model's server said {error.response.status_code}") from error
    except (httpx.HTTPError, httpx.InvalidURL, LookupError, TypeError, ValueError) as error:
        raise ModelError(f"the model did not answer ({type(error).__name__})") from error
