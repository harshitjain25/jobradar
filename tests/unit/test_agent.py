"""Matching, the grounding check, and application helpers. No database or LLM needed."""

import pytest

from agent import applications, grounding, tailor
from agent.matching import ResumeView, build_filters, level_points, score_job, similarity_points
from agent.profile import Profile

RESUME_LINES = [
    "CRDN Software Developer Intern May 2026 - Aug 2026",
    "Built features with Next.js, React and PostgreSQL across web and mobile.",
    "Reduced inventory completion time by 50% in a production pilot.",
    "Skills: Python, SQL, React, PostgreSQL, Docker, Kafka",
]
RESUME = {
    "skills": ["Python", "SQL", "React", "PostgreSQL", "Docker", "Kafka", "Next.js"],
    "text": "\n".join(RESUME_LINES),
    "lines": RESUME_LINES,
    "years_experience": 1.0,
}
VIEW = ResumeView.from_row(RESUME)


def job(**overrides) -> dict:
    base = {
        "job_key": "greenhouse:acme:1",
        "title": "Software Engineer",
        "company_name": "Acme",
        "seniority": "junior",
        "years_min": None,
        "required_skills": ["Python", "Postgres", "Kubernetes"],
        "preferred_skills": ["Kafka", "Rust"],
        "visa_sponsorship": "unspecified",
        "new_grad_friendly": True,
    }
    return {**base, **overrides}


# ---------------------------------------------------------------------- matching


def test_skills_match_through_aliases_and_resume_text():
    assert VIEW.has("postgres") and VIEW.has("PostgreSQL")  # alias
    assert VIEW.has("Next.js")
    assert not VIEW.has("Kubernetes")
    assert not VIEW.has("Java")  # "JavaScript" or "Java" must not match by prefix
    assert not ResumeView({"javascript"}, "javascript", 0).has("Java")


def test_score_explains_matched_and_missing_skills():
    m = score_job(job(), cosine=0.85, resume=VIEW, profile=Profile(needs_sponsorship=True))
    assert m.matched_required == ["Python", "Postgres"]
    assert m.missing_required == ["Kubernetes"]
    assert m.matched_preferred == ["Kafka"]
    # similarity 1.0 * 45 + skills 2/3 * 35 + level 1.0 * 20
    assert m.score == round(45 + 35 * 2 / 3 + 20)
    assert "Does not mention visa sponsorship." in m.notes


def test_job_without_required_skills_is_scored_on_the_other_signals():
    m = score_job(job(required_skills=[]), 0.85, VIEW, Profile())
    assert "skills" not in m.parts and m.score == 100


def test_senior_job_scores_lower_and_says_why():
    junior = score_job(job(), 0.7, VIEW, Profile())
    senior = score_job(job(seniority="senior", years_min=5), 0.7, VIEW, Profile())
    assert senior.score < junior.score
    assert any("5+ years" in n for n in senior.notes)


def test_score_helpers_stay_between_0_and_1():
    assert similarity_points(0.2) == 0 and similarity_points(0.99) == 1
    assert level_points(1, 1) == 1 and level_points(0, 3) == 0 and level_points(0, 10) == 0


def test_filters_come_from_the_profile():
    where, params = build_filters(
        Profile(role_families=["data_engineering"], countries=["us"], needs_sponsorship=True)
    )
    assert "j.role_family = ANY(%(role_families)s)" in where
    assert "j.visa_sponsorship <> 'no'" in where
    assert params == {"role_families": ["data_engineering"], "countries": ["US"]}


# ---------------------------------------------------------------------- grounding

VOCAB = grounding.build_vocabulary(["Python", "Kubernetes", "PostgreSQL"])


def flags(text, lines, **kw):
    return [f.kind for f in grounding.check_claim(text, lines, RESUME_LINES, VIEW, VOCAB, **kw)]


def test_faithful_rewording_passes():
    text = "Cut inventory completion time by 50% during a production pilot."
    assert flags(text, [3], is_bullet=True) == []


def test_invented_number_is_flagged():
    assert flags("Reduced inventory completion time by 70%.", [3]) == ["number"]


def test_number_from_another_line_is_flagged_with_where_it_was_found():
    [flag] = grounding.check_claim("Improved React pages by 50%.", [2], RESUME_LINES, VIEW, VOCAB)
    assert flag.kind == "number" and "elsewhere in your resume" in flag.message


def test_technology_not_in_resume_is_flagged():
    assert flags("Built features with React and Kubernetes.", [2]) == ["technology"]


def test_missing_or_impossible_citation_is_flagged():
    assert flags("Built features with React.", []) == ["no_source"]
    assert flags("Built features with React.", [99]) == ["bad_line", "no_source"]


def test_bullet_that_drifts_from_its_source_is_flagged():
    text = "Led a cross-functional team to architect a distributed microservices platform."
    assert "weak_support" in flags(text, [2], is_bullet=True)


def test_numbers_are_compared_by_value_not_formatting():
    assert grounding.numbers_in("10,000+ users and 26K postings, 3 teams") == {"10000", "26"}
    assert grounding.numbers_in("grew 15%") == {"15%"}


def test_check_attaches_flags_and_counts_them():
    draft = tailor.Draft(
        fit_summary="ok",
        gaps=[],
        tailored_bullets=[
            tailor.Sourced(
                text="Reduced inventory completion time by 50% in a pilot.", source_lines=[3]
            ),
            tailor.Sourced(text="Scaled Kubernetes clusters to 400 nodes.", source_lines=[2]),
        ],
        cover_letter=[tailor.Sourced(text="Acme serves 40 million users.", source_lines=[])],
        answers=[],
    )
    package = tailor.check(draft, RESUME, job(), "Acme serves 40 million users.", {0: "overstated"})
    assert package["grounding"] == {"claims": 3, "flagged": 2}
    assert [f["kind"] for f in package["tailored_bullets"][0]["flags"]] == ["verifier"]
    kinds = {f["kind"] for f in package["tailored_bullets"][1]["flags"]}
    assert {"number", "technology"} <= kinds
    assert package["cover_letter"][0]["flags"] == []  # a statement about the company only


# ---------------------------------------------------------------------- applications


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://job-boards.greenhouse.io/braze/jobs/8383352", ("greenhouse:braze:8383352", None)),
        ("https://boards.greenhouse.io/acme/jobs/123?gh_src=x#app", ("greenhouse:acme:123", None)),
        (
            "https://jobs.lever.co/zoox/15b6716e-5b08-4e04-a0c7-00532b82fa69/apply",
            ("lever:zoox:15b6716e-5b08-4e04-a0c7-00532b82fa69", None),
        ),
        (
            "https://jobs.ashbyhq.com/notion/e32799d2-8ef8-4803-8189-c72514afa816/application",
            ("ashby:notion:e32799d2-8ef8-4803-8189-c72514afa816", None),
        ),
        ("https://careers.acme.com/open-roles?gh_jid=555", (None, "greenhouse:%:555")),
        ("https://example.com/jobs/1", (None, None)),
    ],
)
def test_job_is_recognised_from_the_application_page_url(url, expected):
    assert applications.job_key_from_url(url) == expected


def test_unknown_status_is_rejected_before_touching_the_database():
    with pytest.raises(ValueError):
        applications.set_status(None, 1, "ghosted")


def test_matching_eval_precision_and_baseline():
    from evals.matching.score import score

    ranking = {f"j{i}": {"rank": i, "score": 100 - i} for i in range(1, 41)}
    labels = {f"j{i}": "good" if i <= 8 else "bad" for i in range(1, 31)}
    labels["j30"], labels["j31"] = "good", "?"
    result = score(labels, ranking)
    assert result["precision_at_10"] == 0.8
    assert result["precision_at_25"] == 8 / 25
    assert result["baseline_lower_ranked"] == 1 / 5  # ranks 26-30, one good
    assert result["unlabeled"] == 1
