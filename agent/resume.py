"""Resume: PDF -> text -> structured profile (Claude) -> embedding -> core.resumes."""

import io
import json
import re

from pydantic import BaseModel, Field, field_validator

from enrichment.schema import Seniority, normalize_skills

from .llm import StructuredLLM

SYSTEM_PROMPT = """You read a resume and copy its facts into a fixed schema.

Rules:
- Use only what the resume says. Never add, improve or infer achievements.
- Copy each bullet point word for word, one list item per bullet.
- skills: every concrete technology, language, framework, database, cloud service and tool
  named anywhere in the resume (skills section, experience and projects). Canonical product
  names, no soft skills.
- years_experience: total professional experience (full-time jobs and internships, not
  coursework or personal projects), in years, from the dates given. Use 0 if there is none.
- level: the level this person would be hired at today."""


class Education(BaseModel):
    school: str
    degree: str = Field(description='e.g. "MS Computer Science"')
    graduation: str | None = Field(description="Graduation month and year as written, if given.")


class Experience(BaseModel):
    company: str
    title: str
    dates: str | None
    bullets: list[str]


class Project(BaseModel):
    name: str
    technologies: list[str]
    bullets: list[str]


class ResumeProfile(BaseModel):
    name: str
    email: str | None
    phone: str | None
    location: str | None
    links: list[str]
    headline: str = Field(description="One sentence describing this candidate, facts only.")
    education: list[Education]
    experience: list[Experience]
    projects: list[Project]
    skills: list[str]
    years_experience: float
    level: Seniority

    @field_validator("skills")
    @classmethod
    def _skills(cls, v: list[str]) -> list[str]:
        return normalize_skills(v)


def pdf_to_text(pdf: bytes) -> str:
    from pypdf import PdfReader  # lazy: only needed when a resume is uploaded

    pages = [page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages]
    return clean_text("\n".join(pages))


def clean_text(text: str) -> str:
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def to_lines(text: str) -> list[str]:
    """The resume as a list of lines. Line numbers (starting at 1) are how generated text
    points back at its evidence."""
    return [line for line in text.splitlines() if line.strip()]


def numbered(lines: list[str]) -> str:
    return "\n".join(f"[{i}] {line}" for i, line in enumerate(lines, start=1))


def embedding_text(p: ResumeProfile) -> str:
    """Written in the same style as the job embedding text, so the two land close together
    when they describe the same kind of work."""
    titles = ", ".join(dict.fromkeys(e.title for e in p.experience))
    return (
        f"{p.headline} Experience as: {titles}. "
        f"Level: {p.level.replace('_', ' ')}. Skills: {', '.join(p.skills)}."
    )


def parse_resume(llm: StructuredLLM, text: str):
    """Returns (ResumeProfile, CallStats)."""
    return llm.ask(ResumeProfile, SYSTEM_PROMPT, f"<resume>\n{text}\n</resume>", effort="low")


def store(conn, filename: str, pdf: bytes, text: str, profile: ResumeProfile, embedding) -> int:
    with conn.transaction():
        conn.execute("UPDATE core.resumes SET is_active = FALSE WHERE is_active")
        row = conn.execute(
            """INSERT INTO core.resumes
                   (filename, pdf, text, lines, parsed, skills, years_experience, embedding)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                filename,
                pdf,
                text,
                to_lines(text),
                json.dumps(profile.model_dump()),
                profile.skills,
                profile.years_experience,
                embedding,
            ),
        ).fetchone()
    return row[0]


def load_active(conn) -> dict | None:
    row = conn.execute(
        """SELECT id, filename, text, lines, parsed, skills, years_experience, embedding,
                  created_at
           FROM core.resumes WHERE is_active"""
    ).fetchone()
    if not row:
        return None
    keys = (
        "id",
        "filename",
        "text",
        "lines",
        "parsed",
        "skills",
        "years_experience",
        "embedding",
        "created_at",
    )
    return dict(zip(keys, row, strict=True))
