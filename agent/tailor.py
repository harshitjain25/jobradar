"""Write the application package for one job, then check it.

generate():  Claude (Sonnet) writes tailored bullets, a cover letter and answers to common
             questions. Every statement about the candidate must cite resume line numbers.
verify():    a different, cheaper model (Haiku) reads each statement next to the lines it
             cites and says whether those lines really support it.
check():     the code-only grounding check (agent/grounding.py).
The package is saved with every flag attached; nothing is hidden or silently rewritten.
"""

from dataclasses import asdict
from typing import Literal

from pydantic import BaseModel, Field

from . import grounding
from .llm import StructuredLLM
from .matching import Match, ResumeView
from .resume import numbered

WRITER_PROMPT = """You help a job seeker prepare an application. You are given their resume
with numbered lines, one job posting, and a skills comparison.

The one rule that matters most: never invent or inflate experience.
- Every statement about the candidate must come from specific resume lines. Put those line
  numbers in source_lines. If the resume does not support something, do not write it.
- Do not add numbers, technologies, employers, titles, dates or outcomes that are not in the
  cited lines. Do not turn "worked with" into "led", or "course project" into "production".
- When you name an employer, project, school or job title, also cite the resume line that
  states it, not only the bullet under it.
- If the job needs a skill the resume lacks, never claim it. List it under gaps instead.
- Statements about the company or role must come from the posting.

What to write:
- fit_summary: two or three honest sentences, addressed to the candidate ("you"), on how
  well they fit this job.
- gaps: what the job asks for that the resume does not show. Be specific and honest.
- tailored_bullets: the 5 or 6 resume bullets most relevant to this job, lightly reworded to
  lead with what this job cares about. Keep every fact and figure exactly as it is.
- cover_letter: 3 short paragraphs, first person, plain and specific, no cliches such as
  "I am excited to apply" or "fast-paced environment". For a paragraph with no statement
  about the candidate, source_lines may be empty.
- answers: answer each question given, in first person, 60 to 110 words each."""

VERIFIER_PROMPT = """You check job-application text against a resume. For each numbered claim
you get the text and the resume lines it cites.

Mark a claim "supported" only if everything it says about the candidate is stated in the
cited lines. Rewording is fine. Mark it "unsupported" if it adds or changes any fact: a
number, a technology, a role or level of responsibility, a result, a scale, or a time span.
Statements about the company or the job are not claims about the candidate; ignore them.
In reason, name the exact phrase that is not supported, or write "ok"."""

DEFAULT_QUESTIONS = [
    "Why are you interested in this role?",
    "Describe a project you are proud of and your part in it.",
]


class Sourced(BaseModel):
    text: str
    source_lines: list[int] = Field(description="Resume line numbers this text is based on.")


class Answer(BaseModel):
    question: str
    answer: str
    source_lines: list[int]


class Draft(BaseModel):
    fit_summary: str
    gaps: list[str]
    tailored_bullets: list[Sourced]
    cover_letter: list[Sourced]
    answers: list[Answer]


class Verdict(BaseModel):
    claim: int
    verdict: Literal["supported", "unsupported"]
    reason: str


class Verdicts(BaseModel):
    verdicts: list[Verdict]


def job_block(job: dict, description: str, match: Match) -> str:
    return (
        f"<job>\nTitle: {job['title']}\nCompany: {job['company_name']}\n"
        f"Level: {job['seniority']}\n\n{description[:9000]}\n</job>\n\n"
        "<skills_comparison>\n"
        f"Required skills the resume shows: {', '.join(match.matched_required) or 'none'}\n"
        f"Required skills the resume does NOT show: {', '.join(match.missing_required) or 'none'}\n"
        f"Preferred skills the resume shows: {', '.join(match.matched_preferred) or 'none'}\n"
        "</skills_comparison>"
    )


def generate(
    llm: StructuredLLM, resume_lines: list[str], job: dict, description: str, match: Match
):
    questions = "\n".join(f"- {q}" for q in DEFAULT_QUESTIONS)
    user = (
        f"<resume>\n{numbered(resume_lines)}\n</resume>\n\n"
        f"{job_block(job, description, match)}\n\n<questions>\n{questions}\n</questions>"
    )
    return llm.ask(Draft, WRITER_PROMPT, user, max_tokens=12000, effort="medium")


def claims_of(draft: Draft) -> list[dict]:
    """Flatten the draft into one list of checkable claims."""
    claims = []
    for i, b in enumerate(draft.tailored_bullets):
        claims.append(
            {
                "section": "tailored_bullets",
                "index": i,
                "text": b.text,
                "source_lines": b.source_lines,
                "is_bullet": True,
            }
        )
    for i, p in enumerate(draft.cover_letter):
        claims.append(
            {
                "section": "cover_letter",
                "index": i,
                "text": p.text,
                "source_lines": p.source_lines,
                "is_bullet": False,
            }
        )
    for i, a in enumerate(draft.answers):
        claims.append(
            {
                "section": "answers",
                "index": i,
                "text": a.answer,
                "source_lines": a.source_lines,
                "is_bullet": False,
            }
        )
    return claims


def verify(llm: StructuredLLM, claims: list[dict], resume_lines: list[str]):
    """Second opinion from a different model. Returns ({claim position: reason}, stats)."""
    blocks = []
    for n, c in enumerate(claims, start=1):
        cited = "\n".join(
            f"  [{i}] {resume_lines[i - 1]}"
            for i in c["source_lines"]
            if 1 <= i <= len(resume_lines)
        )
        blocks.append(f"Claim {n}:\n  {c['text']}\nCited resume lines:\n{cited or '  (none)'}")
    result, stats = llm.ask(Verdicts, VERIFIER_PROMPT, "\n\n".join(blocks), effort="low")
    unsupported = {
        v.claim - 1: v.reason
        for v in result.verdicts
        if v.verdict == "unsupported" and 1 <= v.claim <= len(claims)
    }
    return unsupported, stats


def check(draft: Draft, resume: dict, job: dict, description: str, verifier_flags: dict) -> dict:
    """Run the code-only check on every claim and merge in the verifier's flags."""
    view = ResumeView.from_row(resume)
    vocabulary = grounding.build_vocabulary(job["required_skills"] + job["preferred_skills"])
    # A cover letter may repeat figures from the posting ("your 40M users"); allow those there.
    job_numbers = grounding.numbers_in(description)
    package = draft.model_dump()
    total = flagged = 0
    for position, claim in enumerate(claims_of(draft)):
        has_candidate_claim = claim["is_bullet"] or bool(claim["source_lines"])
        flags = []
        if has_candidate_claim:
            flags = grounding.check_claim(
                claim["text"],
                claim["source_lines"],
                resume["lines"],
                view,
                vocabulary,
                is_bullet=claim["is_bullet"],
                allowed_numbers=None if claim["is_bullet"] else job_numbers,
            )
        else:
            # No citation: still make sure it names no technology the resume lacks.
            flags = [
                grounding.Flag("technology", f'Mentions "{t}", which is not in your resume.')
                for t in sorted(grounding.technologies_in(claim["text"], vocabulary))
                if not view.has(t)
            ]
        if position in verifier_flags:
            flags.append(grounding.Flag("verifier", verifier_flags[position]))
        package[claim["section"]][claim["index"]]["flags"] = [asdict(f) for f in flags]
        total += 1
        flagged += bool(flags)
    package["grounding"] = {"claims": total, "flagged": flagged}
    return package


def build_package(writer, verifier, resume: dict, job: dict, description: str, match: Match):
    """Returns (package dict, [CallStats for writer, CallStats for verifier])."""
    draft, writer_stats = generate(writer, resume["lines"], job, description, match)
    verifier_flags, verifier_stats = verify(verifier, claims_of(draft), resume["lines"])
    package = check(draft, resume, job, description, verifier_flags)
    return package, [writer_stats, verifier_stats]
