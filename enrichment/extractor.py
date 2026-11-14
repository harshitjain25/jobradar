"""Ask Claude to read one job posting and return a validated JobExtraction.

Every call is measured (tokens, cost, latency, outcome) so we can report cost per 1k jobs
and see failure rates. Failures are raised as ExtractionError with a short `kind`, which the
worker uses to send the message to the dead-letter queue instead of retrying forever.
"""

import json
import time
from dataclasses import dataclass

import anthropic
import pydantic

from .schema import JobExtraction

EXTRACTOR_VERSION = "extract-v1"  # bump when the prompt or schema changes -> re-extraction

# USD per million tokens, prompts up to 100K tokens (Claude API list prices).
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

SYSTEM_PROMPT = """You read job postings and extract facts into a fixed schema
for a job-search tool.

Rules:
- Use only what the posting says. When something is not stated, use null, an empty list, or
  "unspecified". Never guess a salary, a visa policy, or years of experience.
- Skills are concrete technologies, languages, frameworks, cloud services, databases and tools
  (e.g. Python, PostgreSQL, Kafka, AWS, React, Kubernetes, dbt, PyTorch). Use the canonical
  product name. Do not list soft skills ("communication") or generic phrases ("coding").
  Put a skill in required_skills only if the posting presents it as required; "nice to have",
  "preferred", "bonus" or "familiarity with" go in preferred_skills.
- years_min/years_max come from explicit statements like "3+ years" (min 3, max null) or
  "2-4 years" (min 2, max 4). If several are given, use the one for the main requirement.
- seniority: judge from the title first, then the requirements. "Senior", "Sr." -> senior;
  "Staff", "Principal" -> staff_principal; "New Grad", "Early Career", "University" -> new_grad;
  internships -> intern; people managers -> manager or director_plus.
- visa_sponsorship: "yes" only if the posting says it sponsors or supports visas; "no" only if it
  says it cannot sponsor or requires existing work authorization without sponsorship.
- salary: only when a pay figure appears. Convert "$150K" to 150000. Keep the stated period.
- countries: where the job can be done, from the listed locations and remote text.
- new_grad_friendly: true when someone with 0-1 years of experience could realistically apply.
- summary: one or two plain sentences about the work itself, no marketing language."""


@dataclass
class CallStats:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    request_id: str | None = None


class ExtractionError(Exception):
    def __init__(self, kind: str, message: str, stats: CallStats):
        super().__init__(f"{kind}: {message}")
        self.kind = kind  # refusal | truncated | invalid | error
        self.stats = stats


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_price, out_price = PRICES.get(model, (0.0, 0.0))
    return (input_tokens * in_price + output_tokens * out_price) / 1_000_000


def build_user_message(job: dict, company_name: str, description_text: str) -> str:
    header = {
        "company": company_name,
        "title": job.get("title"),
        "locations": job.get("locations"),
        "department": job.get("department"),
        "employment_type": job.get("employment_type"),
        "workplace_type": job.get("workplace_type"),
        "compensation_from_board": job.get("compensation_text"),
    }
    return (
        "Job board fields:\n"
        f"{json.dumps(header, ensure_ascii=False)}\n\n"
        "<posting>\n"
        f"{description_text}\n"
        "</posting>"
    )


class Extractor:
    def __init__(self, model: str = "claude-haiku-5-5", client: anthropic.Anthropic | None = None):
        self.model = model
        # The SDK retries 429/5xx/connection errors with backoff; raise the default (2).
        self.client = client or anthropic.Anthropic(max_retries=5, timeout=120)

    def extract(self, job: dict, company_name: str, description_text: str):
        """Returns (JobExtraction, CallStats). Raises ExtractionError."""
        stats = CallStats(self.model)
        t0 = time.monotonic()
        try:
            resp = self.client.messages.parse(
                model=self.model,
                max_tokens=8000,  # thinking counts toward this; the JSON itself is ~400 tokens
                system=SYSTEM_PROMPT,
                output_config={"effort": "low"},  # extraction is simple; keep thinking short
                output_format=JobExtraction,
                messages=[
                    {
                        "role": "user",
                        "content": build_user_message(job, company_name, description_text),
                    }
                ],
            )
        except pydantic.ValidationError as exc:
            stats.latency_ms = int((time.monotonic() - t0) * 1000)
            raise ExtractionError("invalid", str(exc)[:500], stats) from exc
        except anthropic.APIStatusError as exc:
            stats.latency_ms = int((time.monotonic() - t0) * 1000)
            stats.request_id = exc.request_id
            raise ExtractionError("error", f"HTTP {exc.status_code}: {exc.message}", stats) from exc
        except anthropic.APIConnectionError as exc:
            stats.latency_ms = int((time.monotonic() - t0) * 1000)
            raise ExtractionError("error", f"connection: {exc}", stats) from exc

        stats.latency_ms = int((time.monotonic() - t0) * 1000)
        stats.request_id = resp._request_id
        stats.input_tokens = resp.usage.input_tokens
        stats.output_tokens = resp.usage.output_tokens
        stats.cost_usd = cost_usd(self.model, stats.input_tokens, stats.output_tokens)

        if resp.stop_reason == "refusal":
            category = resp.stop_details.category if resp.stop_details else None
            raise ExtractionError("refusal", f"category={category}", stats)
        if resp.stop_reason == "max_tokens":
            raise ExtractionError("truncated", "hit max_tokens", stats)
        if resp.parsed_output is None:
            raise ExtractionError("invalid", "no parsed output", stats)
        return resp.parsed_output, stats
