"""The grounding check: generated application text must never invent experience.

Every generated statement about the candidate carries the resume line numbers it is based on.
This module checks those statements with plain code (no LLM), so the result is repeatable:

  1. it must cite at least one resume line, and the line numbers must exist
  2. every number in it (40%, 3 years, 10,000) must appear in the cited lines
  3. every technology it names must appear somewhere in the resume
  4. a rewritten bullet must share most of its meaningful words with the lines it cites

Anything that fails is returned as a flag and shown to the user next to the text.
A second, independent check by a different model (agent/tailor.py: verify) catches meaning
changes that word matching cannot see.
"""

import re
from dataclasses import dataclass

from enrichment.schema import SKILL_ALIASES

from .matching import ResumeView, canonical

NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s?(?:%|k\b|m\b|\+)?", re.IGNORECASE)
WORD = re.compile(r"[a-z][a-z0-9+#.]*")
STOPWORDS = frozenset(
    """a an and are as at be been by for from has have i in into is it its my of on or our that the
    their this to using used was were which while with within across over under through via per
    also both more most new than then them they you your we""".split()
)
MIN_BULLET_OVERLAP = 0.5


@dataclass
class Flag:
    kind: str  # no_source | bad_line | number | technology | weak_support
    message: str


def numbers_in(text: str) -> set[str]:
    """Numbers reduced to their digits, so "10,000", "10000" and "10,000+" are the same.
    Single digits are skipped: "a 2-person team" style words are not factual claims worth
    blocking, and bracketed citations are never part of the text."""
    found = set()
    for raw in NUMBER.findall(text):
        digits = re.sub(r"[^\d.]", "", raw).rstrip(".")
        if len(digits.replace(".", "")) >= 2 or "%" in raw or "$" in raw:
            found.add(digits + ("%" if "%" in raw else ""))
    return found


def stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def content_words(text: str) -> set[str]:
    return {stem(w) for w in WORD.findall(text.lower()) if len(w) > 3 and w not in STOPWORDS}


def technologies_in(text: str, vocabulary: set[str]) -> set[str]:
    """Which known technology names appear in the text (as whole words)."""
    low = text.lower()
    found = set()
    for term in vocabulary:
        if re.search(rf"(?<![a-z0-9+#]){re.escape(term)}(?![a-z0-9+#])", low):
            found.add(term)
    return found


def build_vocabulary(job_skills: list[str]) -> set[str]:
    """Technology names worth checking: the job's skills plus our alias list.
    Very short names ("go", "r", "c") are skipped because they are also ordinary words."""
    terms = {canonical(s) for s in job_skills} | {v.lower() for v in SKILL_ALIASES.values()}
    return {t for t in terms if len(t) >= 3}


def check_claim(
    text: str,
    source_lines: list[int],
    resume_lines: list[str],
    resume: ResumeView,
    vocabulary: set[str],
    is_bullet: bool = False,
    allowed_numbers: set[str] | None = None,
) -> list[Flag]:
    flags: list[Flag] = []
    valid = [n for n in source_lines if 1 <= n <= len(resume_lines)]
    if len(valid) < len(source_lines):
        flags.append(Flag("bad_line", "Cites a resume line that does not exist."))
    if not valid:
        flags.append(Flag("no_source", "Does not point to any line of your resume."))
    cited = " ".join(resume_lines[n - 1] for n in valid)

    known_numbers = numbers_in(cited) | (allowed_numbers or set())
    for number in sorted(numbers_in(text) - known_numbers):
        where = "elsewhere in your resume" if number in numbers_in(resume.text) else "nowhere"
        flags.append(
            Flag("number", f'The figure "{number}" is not in the cited lines (found {where}).')
        )

    for tech in sorted(technologies_in(text, vocabulary)):
        if not resume.has(tech):
            flags.append(Flag("technology", f'Mentions "{tech}", which is not in your resume.'))

    if is_bullet and valid:
        words = content_words(text)
        if words:
            overlap = len(words & content_words(cited)) / len(words)
            if overlap < MIN_BULLET_OVERLAP:
                flags.append(
                    Flag(
                        "weak_support",
                        f"Only {overlap:.0%} of its wording comes from the cited lines.",
                    )
                )
    return flags
