"""The user's preferences and standard application answers (stored as one JSON row)."""

from typing import Literal

from pydantic import BaseModel, Field

from enrichment.schema import RoleFamily, Seniority


class Profile(BaseModel):
    # ---- what to look for (used by matching) ----
    role_families: list[RoleFamily] = Field(default_factory=list, description="empty = any")
    levels: list[Seniority] = Field(default_factory=list, description="empty = any")
    countries: list[str] = Field(default_factory=lambda: ["US"], description="empty = anywhere")
    needs_sponsorship: bool = False
    remote_only: bool = False

    # ---- standard answers (used by the browser extension to fill forms) ----
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    website_url: str = ""
    current_company: str = ""
    school: str = ""
    degree: str = ""
    graduation_date: str = ""
    work_authorization: str = Field("", description='e.g. "F-1 student, eligible for OPT"')
    authorized_to_work: Literal["", "yes", "no"] = ""
    earliest_start_date: str = ""
    salary_expectation: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


def load(conn) -> Profile:
    row = conn.execute("SELECT data FROM core.profile WHERE id = 1").fetchone()
    return Profile.model_validate(row[0]) if row else Profile()


def save(conn, profile: Profile) -> None:
    conn.execute(
        """INSERT INTO core.profile (id, data) VALUES (1, %s)
           ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data, updated_at = now()""",
        (profile.model_dump_json(),),
    )
