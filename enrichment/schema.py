"""The shape of what the LLM must return for every job posting.

Pydantic gives us two things: a JSON schema the API uses to constrain the output
(structured outputs), and validation on our side. Enum-like fields use Literal so
the model can only pick from a fixed list, which keeps the data groupable in SQL.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

RoleFamily = Literal[
    "software_engineering",
    "data_engineering",
    "data_science",
    "ml_ai_engineering",
    "data_analytics",
    "devops_sre_infra",
    "security",
    "mobile",
    "qa_test",
    "solutions_forward_deployed",
    "research",
    "hardware",
    "product_management",
    "design",
    "sales",
    "marketing",
    "customer_success_support",
    "operations",
    "finance_legal_hr",
    "other",
]
Seniority = Literal[
    "intern", "new_grad", "junior", "mid", "senior", "staff_principal", "manager", "director_plus"
]
Degree = Literal["none", "bachelors", "masters", "phd", "unspecified"]
TriState = Literal["yes", "no", "unspecified"]
RemotePolicy = Literal["remote", "hybrid", "onsite", "unspecified"]
SalaryPeriod = Literal["year", "month", "hour"]


class Salary(BaseModel):
    min: float | None = Field(description="Lowest amount stated, as a plain number.")
    max: float | None = Field(description="Highest amount stated, as a plain number.")
    currency: str = Field(description="ISO 4217 code, e.g. USD, EUR, GBP.")
    period: SalaryPeriod


class JobExtraction(BaseModel):
    role_family: RoleFamily
    seniority: Seniority = Field(
        description="Level of the role. Use new_grad only if it targets recent graduates."
    )
    years_min: int | None = Field(description="Minimum years of experience required, if stated.")
    years_max: int | None = Field(description="Maximum years in a stated range, if any.")
    required_skills: list[str] = Field(
        description="Concrete technologies/tools/languages listed as required. Canonical names."
    )
    preferred_skills: list[str] = Field(
        description="Concrete technologies listed as nice-to-have / preferred / bonus."
    )
    degree_min: Degree = Field(description="Lowest degree that satisfies the requirement.")
    visa_sponsorship: TriState = Field(
        description="yes only if the text says it sponsors; no only if it says it does not."
    )
    remote_policy: RemotePolicy
    countries: list[str] = Field(description="ISO 3166-1 alpha-2 codes where the role can be done.")
    salary: Salary | None = Field(description="Only if a pay figure appears. Never guess.")
    new_grad_friendly: bool = Field(
        description="True if a candidate with 0-1 years of experience could realistically apply."
    )
    summary: str = Field(description="One or two plain sentences on what the person will do.")

    @field_validator("required_skills", "preferred_skills")
    @classmethod
    def _normalize_skills(cls, skills: list[str]) -> list[str]:
        return normalize_skills(skills)

    @field_validator("countries")
    @classmethod
    def _upper_countries(cls, codes: list[str]) -> list[str]:
        return sorted({c.strip().upper() for c in codes if len(c.strip()) == 2})


# The LLM is told to use canonical names, but a small alias map catches the usual drift
# so "Postgres", "postgresql" and "PostgreSQL" all count as one skill on the dashboard.
SKILL_ALIASES = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "golang": "Go",
    "go": "Go",
    "amazon web services": "AWS",
    "aws": "AWS",
    "google cloud": "GCP",
    "google cloud platform": "GCP",
    "gcp": "GCP",
    "microsoft azure": "Azure",
    "azure": "Azure",
    "react.js": "React",
    "reactjs": "React",
    "react": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "python": "Python",
    "sql": "SQL",
    "apache kafka": "Kafka",
    "kafka": "Kafka",
    "apache spark": "Spark",
    "spark": "Spark",
    "pyspark": "PySpark",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "terraform": "Terraform",
    "docker": "Docker",
    "llms": "LLMs",
    "llm": "LLMs",
    "large language models": "LLMs",
    "machine learning": "Machine Learning",
    "ml": "Machine Learning",
}


def normalize_skills(skills: list[str]) -> list[str]:
    seen, out = set(), []
    for s in skills:
        s = " ".join(s.split()).strip(" .,;")
        if not s or len(s) > 60:
            continue
        canonical = SKILL_ALIASES.get(s.lower(), s)
        if canonical.lower() not in seen:
            seen.add(canonical.lower())
            out.append(canonical)
    return out
