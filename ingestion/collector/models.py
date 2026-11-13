"""The one shape every job takes, whichever board it came from."""

import hashlib
import json
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Company:
    id: int
    name: str
    ats: str  # greenhouse | lever | ashby
    board_slug: str

    @property
    def label(self) -> str:
        return f"{self.ats}/{self.board_slug}"


@dataclass(frozen=True)
class NormalizedJob:
    external_id: str
    title: str
    locations: list[str] = field(default_factory=list)
    department: str | None = None
    employment_type: str | None = None  # Full-time, Intern, Contract...
    workplace_type: str | None = None  # Remote, Hybrid, On-site
    is_remote: bool | None = None
    url: str | None = None
    apply_url: str | None = None
    posted_at: str | None = None  # ISO-8601
    updated_at: str | None = None  # ISO-8601, only some boards provide it
    compensation_text: str | None = None
    description_html: str = ""

    # Fields that define "the job changed". Timestamps are excluded on purpose:
    # some boards bump updated_at without changing anything a candidate would notice.
    FINGERPRINT_FIELDS = (
        "title",
        "locations",
        "department",
        "employment_type",
        "workplace_type",
        "is_remote",
        "compensation_text",
        "description_html",
    )

    def job_key(self, company: Company) -> str:
        """Globally unique, stable id. Also the Kafka message key."""
        return f"{company.ats}:{company.board_slug}:{self.external_id}"

    def fingerprint(self) -> str:
        data = {f: getattr(self, f) for f in self.FINGERPRINT_FIELDS}
        canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return asdict(self)
