"""One helper for every "ask Claude for JSON in this exact shape" call in the agent.

Same approach as the enrichment extractor: send a JSON schema, read token usage and the stop
reason first, then validate with Pydantic. A truncated or invalid answer is tried once more.
"""

import time
from typing import TypeVar

import anthropic
import pydantic

from enrichment.extractor import CallStats, ExtractionError, cost_usd

T = TypeVar("T", bound=pydantic.BaseModel)

DEFAULT_MODEL = "claude-sonnet-5-5"  # tailoring needs better writing than bulk extraction
MAX_ATTEMPTS = 2


class LLMError(ExtractionError):
    """kind is one of: refusal | truncated | invalid | error"""


class StructuredLLM:
    def __init__(self, model: str = DEFAULT_MODEL, client: anthropic.Anthropic | None = None):
        self.model = model
        self.client = client or anthropic.Anthropic(max_retries=4, timeout=180)

    def ask(
        self,
        output: type[T],
        system: str,
        user: str,
        max_tokens: int = 8000,
        effort: str = "medium",
    ) -> tuple[T, CallStats]:
        stats = CallStats(self.model)
        schema = anthropic.transform_schema(output.model_json_schema())
        t0 = time.monotonic()
        try:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                try:
                    return self._attempt(output, schema, system, user, max_tokens, effort, stats)
                except LLMError as exc:
                    if exc.kind not in ("truncated", "invalid") or attempt == MAX_ATTEMPTS:
                        raise
        finally:
            stats.latency_ms = int((time.monotonic() - t0) * 1000)
        raise AssertionError("unreachable")

    def _attempt(self, output, schema, system, user, max_tokens, effort, stats):
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.APIStatusError as exc:
            stats.request_id = exc.request_id
            raise LLMError("error", f"HTTP {exc.status_code}: {exc.message}", stats) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("error", f"connection: {exc}", stats) from exc

        stats.request_id = resp._request_id
        stats.input_tokens += resp.usage.input_tokens
        stats.output_tokens += resp.usage.output_tokens
        stats.cost_usd = cost_usd(self.model, stats.input_tokens, stats.output_tokens)

        if resp.stop_reason == "refusal":
            raise LLMError("refusal", "the model declined", stats)
        if resp.stop_reason == "max_tokens":
            raise LLMError("truncated", "hit max_tokens", stats)
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            return output.model_validate_json(text), stats
        except pydantic.ValidationError as exc:
            raise LLMError("invalid", str(exc)[:500], stats) from exc
