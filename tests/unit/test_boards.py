"""Normalizers: each board's JSON shape -> NormalizedJob. Fixtures mirror real API fields."""

from ingestion.collector.boards import normalize
from ingestion.collector.models import Company

GH = Company(1, "Stripe", "greenhouse", "stripe")
LV = Company(2, "Palantir", "lever", "palantir")
AB = Company(3, "OpenAI", "ashby", "openai")


def test_greenhouse_unescapes_html_and_maps_fields():
    payload = {
        "jobs": [
            {
                "id": 8172487,
                "title": " Data Engineer ",
                "location": {"name": "Atlanta"},
                "departments": [{"name": "Data"}],
                "absolute_url": "https://x/8172487",
                "first_published": "2026-09-03T13:30:34-04:00",
                "updated_at": "2026-10-29T10:42:09-04:00",
                "content": "&lt;p&gt;Build &amp;amp; ship&lt;/p&gt;",
            }
        ]
    }
    [job] = normalize(GH, payload)
    assert job.external_id == "8172487"
    assert job.title == "Data Engineer"
    assert job.locations == ["Atlanta"]
    assert job.department == "Data"
    assert job.description_html == "<p>Build &amp; ship</p>"
    assert job.job_key(GH) == "greenhouse:stripe:8172487"


def test_lever_joins_description_parts_and_parses_salary():
    payload = [
        {
            "id": "abc",
            "text": "Software Engineer",
            "createdAt": 1786469891368,
            "categories": {"location": "New York, NY", "team": "Eng", "commitment": "Full-time"},
            "workplaceType": "remote",
            "hostedUrl": "https://h",
            "applyUrl": "https://h/apply",
            "description": "<p>Intro</p>",
            "lists": [{"text": "Requirements", "content": "<li>Python</li>"}],
            "additional": "<p>Benefits</p>",
            "salaryRange": {
                "min": 120000,
                "max": 150000,
                "currency": "USD",
                "interval": "per-year",
            },
        }
    ]
    [job] = normalize(LV, payload)
    assert job.description_html == (
        "<p>Intro</p><h3>Requirements</h3><ul><li>Python</li></ul><p>Benefits</p>"
    )
    assert job.locations == ["New York, NY"]
    assert job.is_remote is True
    assert job.employment_type == "Full-time"
    assert job.compensation_text == "USD 120,000–150,000 per year"
    assert job.posted_at.startswith("2026-08-")


def test_ashby_skips_unlisted_and_collects_all_locations():
    payload = {
        "jobs": [
            {
                "id": "a1",
                "title": "ML Engineer",
                "location": "San Francisco",
                "secondaryLocations": [{"location": "Seattle"}],
                "isListed": True,
                "isRemote": False,
                "workplaceType": "Hybrid",
                "descriptionHtml": "<p>x</p>",
                "compensation": {"compensationTierSummary": "$207K – $285K"},
            },
            {"id": "a2", "title": "Hidden", "isListed": False},
        ]
    }
    jobs = normalize(AB, payload)
    assert [j.external_id for j in jobs] == ["a1"]
    assert jobs[0].locations == ["San Francisco", "Seattle"]
    assert jobs[0].compensation_text == "$207K – $285K"


def test_duplicate_ids_on_one_board_are_dropped():
    payload = {"jobs": [{"id": 1, "title": "A"}, {"id": 1, "title": "A again"}]}
    jobs = normalize(GH, payload)
    assert len(jobs) == 1 and jobs[0].title == "A"
