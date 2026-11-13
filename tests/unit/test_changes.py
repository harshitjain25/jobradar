"""Fingerprints and change detection: the heart of incremental loading."""

from dataclasses import replace

from ingestion.collector.changes import MASS_CLOSE_GUARD_MIN_OPEN, compute_changes
from ingestion.collector.models import Company, NormalizedJob

CO = Company(1, "Acme", "greenhouse", "acme")


def job(i, title="Engineer", **kw) -> NormalizedJob:
    return NormalizedJob(external_id=str(i), title=title, description_html="<p>x</p>", **kw)


def key(i) -> str:
    return f"greenhouse:acme:{i}"


def test_fingerprint_is_stable_and_ignores_timestamps():
    a = job(1, updated_at="2026-01-01")
    b = job(1, updated_at="2026-02-02")  # board bumped the timestamp, nothing else
    assert a.fingerprint() == b.fingerprint()
    assert a.fingerprint() != replace(a, title="Senior Engineer").fingerprint()


def test_created_updated_unchanged_closed():
    previous = {
        key(1): job(1).fingerprint(),  # still there, same      -> unchanged
        key(2): job(2).fingerprint(),  # still there, edited    -> updated
        key(3): job(3).fingerprint(),  # gone                   -> closed
    }
    current = [job(1), job(2, title="Engineer II"), job(4)]  # 4 is new -> created
    cs = compute_changes(CO, current, previous)
    assert [j.external_id for j in cs.created] == ["4"]
    assert [j.external_id for j in cs.updated] == ["2"]
    assert [j.external_id for j in cs.unchanged] == ["1"]
    assert cs.closed_keys == [key(3)]
    assert cs.events == 3


def test_first_run_everything_is_created():
    cs = compute_changes(CO, [job(1), job(2)], {})
    assert len(cs.created) == 2 and not cs.closed_keys


def test_rerun_with_no_changes_emits_nothing():
    jobs = [job(1), job(2)]
    previous = {j.job_key(CO): j.fingerprint() for j in jobs}
    cs = compute_changes(CO, jobs, previous)
    assert cs.events == 0 and len(cs.unchanged) == 2


def test_guard_blocks_mass_close_when_big_board_returns_empty():
    previous = {key(i): job(i).fingerprint() for i in range(MASS_CLOSE_GUARD_MIN_OPEN)}
    cs = compute_changes(CO, [], previous)
    assert cs.skipped_mass_close and cs.closed_keys == []


def test_small_board_can_legitimately_close_everything():
    previous = {key(1): job(1).fingerprint()}
    cs = compute_changes(CO, [], previous)
    assert cs.closed_keys == [key(1)] and not cs.skipped_mass_close
