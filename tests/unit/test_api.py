"""API: filter building and input validation. No database needed (the connection is faked)."""

import pytest
from fastapi.testclient import TestClient

from api import queries
from api.main import app, db


def test_filters_default_to_open_jobs_only():
    assert queries.job_filters(None, None, False) == ("status = 'open'", {})


def test_filters_pass_values_as_parameters_not_sql_text():
    where, params = queries.job_filters("data_engineering", "senior", True, "sponsors")
    assert where == (
        "status = 'open' AND role_family = %(role_family)s AND seniority = %(level)s "
        "AND is_us AND visa_sponsorship = 'yes'"
    )
    assert params == {"role_family": "data_engineering", "level": "senior"}


def test_new_grad_friendly_level_uses_the_flag_not_seniority():
    where, params = queries.job_filters(None, "new_grad_friendly", False, "not_ruled_out")
    assert where == "status = 'open' AND new_grad_friendly AND visa_sponsorship <> 'no'"
    assert params == {}


def test_share_handles_an_empty_window():
    assert queries.share(5, 20) == 0.25
    assert queries.share(0, 0) is None


@pytest.fixture
def client():
    app.dependency_overrides[db] = lambda: None  # validation runs before any query
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "url",
    [
        "/api/overview?role_family=wizard",
        "/api/overview?level=legend",
        "/api/skills?days=3",
        "/api/skills?limit=500",
        "/api/skills?role_family=x'; DROP TABLE jobs;--",
        "/api/companies?sort=salary",
        "/api/skills/trend",
    ],
)
def test_bad_input_is_rejected_before_it_reaches_the_database(client, url):
    assert client.get(url).status_code == 422
