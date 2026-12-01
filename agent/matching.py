"""Rank open jobs against the resume and explain each match.

Two steps:
  1. Postgres finds the ~400 jobs whose meaning is closest to the resume (pgvector cosine
     distance), after the hard filters (country, visa, role, level) remove what cannot fit.
  2. Python re-scores those with three signals and builds the explanation:
        similarity   how close the job text is to the resume          (weight 45)
        skills       share of the job's required skills you have       (weight 35)
        level        does your experience meet what the job asks for   (weight 20)
Pure vector search finds the right *kind* of job; the skill and level signals then separate
"a job like mine" from "a job I can actually get". No LLM call is needed here.
"""

import re
from dataclasses import dataclass, field

from enrichment.schema import SKILL_ALIASES

from .profile import Profile

CANDIDATES = 400
WEIGHTS = {"similarity": 0.45, "skills": 0.35, "level": 0.20}

# Years of experience a level usually expects, used when the posting gives no number.
LEVEL_YEARS = {
    "intern": 0,
    "new_grad": 0,
    "junior": 1,
    "mid": 3,
    "senior": 5,
    "staff_principal": 8,
    "manager": 6,
    "director_plus": 10,
}

JOB_COLUMNS = """j.job_key, j.title, c.name AS company_name, j.url, j.role_family, j.seniority,
    j.years_min, j.required_skills, j.preferred_skills, j.visa_sponsorship, j.remote_policy,
    j.countries, j.new_grad_friendly, j.salary_min, j.salary_max, j.salary_currency,
    j.salary_period, j.posted_at, j.summary"""


def canonical(skill: str) -> str:
    return SKILL_ALIASES.get(skill.lower().strip(), skill).lower().strip()


@dataclass
class ResumeView:
    """The parts of the resume that matching needs."""

    skills: set[str]
    text: str
    years: float

    @classmethod
    def from_row(cls, resume: dict) -> "ResumeView":
        return cls(
            skills={canonical(s) for s in resume["skills"]},
            text=resume["text"].lower(),
            years=float(resume["years_experience"]),
        )

    def has(self, skill: str) -> bool:
        """In the parsed skill list, or written anywhere in the resume as a whole word."""
        c = canonical(skill)
        if c in self.skills:
            return True
        return re.search(rf"(?<![a-z0-9+#]){re.escape(c)}(?![a-z0-9+#])", self.text) is not None


@dataclass
class Match:
    job: dict
    score: int = 0
    parts: dict = field(default_factory=dict)
    matched_required: list[str] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)
    matched_preferred: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def similarity_points(cosine: float) -> float:
    """bge-small gives ~0.5 for unrelated text and ~0.85 for a very close match;
    stretch that range to 0..1."""
    return min(1.0, max(0.0, (cosine - 0.5) / 0.35))


def years_needed(job: dict) -> float:
    if job["years_min"] is not None:
        return float(job["years_min"])
    return float(LEVEL_YEARS.get(job["seniority"], 3))


def level_points(resume_years: float, needed: float) -> float:
    """1.0 when you meet the requirement; loses a third for each missing year."""
    return max(0.0, 1.0 - max(0.0, needed - resume_years) / 3)


def score_job(job: dict, cosine: float, resume: ResumeView, profile: Profile) -> Match:
    m = Match(job=job)
    for skill in job["required_skills"]:
        (m.matched_required if resume.has(skill) else m.missing_required).append(skill)
    m.matched_preferred = [s for s in job["preferred_skills"] if resume.has(s)]

    needed = years_needed(job)
    m.parts = {"similarity": similarity_points(cosine), "level": level_points(resume.years, needed)}
    if job["required_skills"]:
        m.parts["skills"] = len(m.matched_required) / len(job["required_skills"])
    # A posting that lists no required skills is scored on the other two signals only.
    total_weight = sum(WEIGHTS[k] for k in m.parts)
    m.score = round(100 * sum(WEIGHTS[k] * v for k, v in m.parts.items()) / total_weight)

    if needed > resume.years + 0.5:
        asks = (
            f"{job['years_min']}+ years"
            if job["years_min"] is not None
            else f"{job['seniority'].replace('_', ' ')}-level experience"
        )
        m.notes.append(f"Asks for {asks}; your resume shows about {resume.years:g}.")
    if job["new_grad_friendly"] and resume.years < 2:
        m.notes.append("Open to candidates with 0-1 years of experience.")
    if job["visa_sponsorship"] == "yes":
        m.notes.append("Says it sponsors visas.")
    elif job["visa_sponsorship"] == "no":
        m.notes.append("Says it does not sponsor visas.")
    elif profile.needs_sponsorship:
        m.notes.append("Does not mention visa sponsorship.")
    return m


def build_filters(profile: Profile) -> tuple[str, dict]:
    where, params = ["j.status = 'open'", "j.embedding IS NOT NULL"], {}
    if profile.role_families:
        where.append("j.role_family = ANY(%(role_families)s)")
        params["role_families"] = list(profile.role_families)
    if profile.levels:
        where.append("j.seniority = ANY(%(levels)s)")
        params["levels"] = list(profile.levels)
    if profile.countries:
        where.append("j.countries && %(countries)s")
        params["countries"] = [c.upper() for c in profile.countries]
    if profile.needs_sponsorship:
        where.append("j.visa_sponsorship <> 'no'")
    if profile.remote_only:
        where.append("j.remote_policy = 'remote'")
    return " AND ".join(where), params


def find_matches(conn, resume: dict, profile: Profile, limit: int = 50) -> list[Match]:
    where, params = build_filters(profile)
    view = ResumeView.from_row(resume)
    with conn.transaction():
        # Keep scanning the vector index until enough rows pass the filters (pgvector 0.8+).
        conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
        conn.execute(f"SET LOCAL hnsw.ef_search = {CANDIDATES}")
        cur = conn.execute(
            f"""SELECT {JOB_COLUMNS}, 1 - (j.embedding <=> %(resume)s) AS cosine
                FROM core.jobs j JOIN core.companies c ON c.id = j.company_id
                WHERE {where}
                ORDER BY j.embedding <=> %(resume)s
                LIMIT {CANDIDATES}""",
            {**params, "resume": resume["embedding"]},
        )
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    matches = [score_job(row, row.pop("cosine"), view, profile) for row in rows]
    matches.sort(key=lambda m: (-m.score, m.job["title"]))
    return matches[:limit]


def match_one(conn, resume: dict, profile: Profile, job_key: str) -> Match | None:
    cur = conn.execute(
        f"""SELECT {JOB_COLUMNS}, 1 - (j.embedding <=> %(resume)s) AS cosine
            FROM core.jobs j JOIN core.companies c ON c.id = j.company_id
            WHERE j.job_key = %(key)s""",
        {"resume": resume["embedding"], "key": job_key},
    )
    row = cur.fetchone()
    if not row:
        return None
    job = dict(zip([d.name for d in cur.description], row, strict=True))
    return score_job(job, job.pop("cosine"), ResumeView.from_row(resume), profile)
