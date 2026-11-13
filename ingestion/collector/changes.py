"""Decide what changed on a board since the last run. Pure function: no I/O, fully unit-tested."""

from dataclasses import dataclass, field

from .models import Company, NormalizedJob

# If a board that had at least this many open jobs suddenly returns zero, assume the API
# glitched rather than the company closing every role at once, and don't close anything.
MASS_CLOSE_GUARD_MIN_OPEN = 10


@dataclass
class ChangeSet:
    created: list[NormalizedJob] = field(default_factory=list)
    updated: list[NormalizedJob] = field(default_factory=list)
    unchanged: list[NormalizedJob] = field(default_factory=list)
    closed_keys: list[str] = field(default_factory=list)
    skipped_mass_close: bool = False

    @property
    def events(self) -> int:
        return len(self.created) + len(self.updated) + len(self.closed_keys)


def compute_changes(
    company: Company,
    current: list[NormalizedJob],
    previous_open: dict[str, str],  # job_key -> fingerprint, for jobs open after the last run
) -> ChangeSet:
    cs = ChangeSet()
    current_keys = set()
    for job in current:
        key = job.job_key(company)
        current_keys.add(key)
        old_fp = previous_open.get(key)
        if old_fp is None:
            cs.created.append(job)  # never seen, or seen before but closed (reopened)
        elif old_fp != job.fingerprint():
            cs.updated.append(job)
        else:
            cs.unchanged.append(job)

    gone = sorted(set(previous_open) - current_keys)
    if not current and len(previous_open) >= MASS_CLOSE_GUARD_MIN_OPEN:
        cs.skipped_mass_close = True
    else:
        cs.closed_keys = gone
    return cs
