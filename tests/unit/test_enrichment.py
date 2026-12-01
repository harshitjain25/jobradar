"""Enrichment: HTML cleanup, schema validation, and the worker's routing/dedupe/DLQ logic.

The worker test uses fakes for Claude, the embedder, Postgres and Kafka, so it runs offline.
"""

import json
from contextlib import contextmanager
from types import SimpleNamespace

import pydantic
import pytest

from enrichment import store, worker
from enrichment.extractor import (
    CallStats,
    ExtractionError,
    Extractor,
    build_user_message,
    cost_usd,
)
from enrichment.html_text import html_to_text
from enrichment.schema import JobExtraction, normalize_skills
from enrichment.worker import EnrichmentWorker, group_by_key

# ---------------------------------------------------------------------- html


def test_html_to_text_keeps_structure():
    raw = (
        "<h2>About</h2><p>We build&nbsp;things.</p><script>x()</script>"
        "<h3>Requirements</h3><ul><li>Python</li><li> 3+ years </li></ul>"
    )
    assert html_to_text(raw) == "About\n\nWe build things.\n\nRequirements\n\n- Python\n- 3+ years"


def test_html_to_text_handles_empty():
    assert html_to_text(None) == "" and html_to_text("") == ""


# ---------------------------------------------------------------------- schema

VALID = {
    "role_family": "data_engineering",
    "seniority": "new_grad",
    "years_min": 0,
    "years_max": None,
    "required_skills": ["python", "Postgres", "PostgreSQL", " SQL ", "communication" * 10],
    "preferred_skills": ["k8s"],
    "degree_min": "bachelors",
    "visa_sponsorship": "unspecified",
    "remote_policy": "hybrid",
    "countries": ["us", "USA", "ca"],
    "salary": {"min": 120000, "max": 150000, "currency": "USD", "period": "year"},
    "new_grad_friendly": True,
    "summary": "Builds pipelines.",
}


def test_schema_normalizes_skills_and_countries():
    ex = JobExtraction.model_validate(VALID)
    assert ex.required_skills == ["Python", "PostgreSQL", "SQL"]  # aliases merged, junk dropped
    assert ex.preferred_skills == ["Kubernetes"]
    assert ex.countries == ["CA", "US"]  # invalid "USA" dropped


def test_schema_rejects_values_outside_the_allowed_lists():
    with pytest.raises(pydantic.ValidationError):
        JobExtraction.model_validate({**VALID, "seniority": "rockstar"})


def test_normalize_skills_dedupes_case_insensitively():
    assert normalize_skills(["React", "react.js", "ReactJS", "dbt"]) == ["React", "dbt"]


def test_cost_and_prompt():
    assert cost_usd("claude-haiku-5-5", 2_000_000, 1_000_000) == pytest.approx(0.70)
    msg = build_user_message({"title": "DE"}, "Acme", "Build things")
    assert '"company": "Acme"' in msg and "<posting>\nBuild things\n</posting>" in msg


# ---------------------------------------------------------------------- extractor (fake client)


class FakeResponse:
    _request_id = "req_test"
    stop_details = None

    def __init__(self, text, stop_reason="end_turn", output_tokens=300):
        self.content = [SimpleNamespace(type="text", text=text)]
        self.stop_reason = stop_reason
        self.usage = SimpleNamespace(input_tokens=4000, output_tokens=output_tokens)


class FakeClient:
    """Stands in for anthropic.Anthropic: returns the queued responses in order."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


GOOD_JSON = JobExtraction.model_validate(VALID).model_dump_json()
RUNAWAY = FakeResponse('{"role_family":"software`}`}`}', "max_tokens", output_tokens=8000)


def test_extractor_sends_the_schema_and_returns_a_validated_job():
    client = FakeClient(FakeResponse(GOOD_JSON))
    ex, stats = Extractor(client=client).extract({"title": "DE"}, "Acme", "Build pipelines")
    assert ex.role_family == "data_engineering"
    assert client.requests[0]["output_config"]["format"]["type"] == "json_schema"
    assert (stats.input_tokens, stats.output_tokens) == (4000, 300)


def test_extractor_retries_a_truncated_answer_and_counts_both_calls():
    client = FakeClient(RUNAWAY, FakeResponse(GOOD_JSON))
    ex, stats = Extractor(client=client).extract({"title": "DE"}, "Acme", "text")
    assert ex.seniority == "new_grad" and len(client.requests) == 2
    assert (stats.input_tokens, stats.output_tokens) == (8000, 8300)
    assert stats.cost_usd == pytest.approx(cost_usd("claude-haiku-5-5", 8000, 8300))


def test_extractor_gives_up_after_two_tries_with_the_right_kind_and_cost():
    client = FakeClient(RUNAWAY, RUNAWAY)
    with pytest.raises(ExtractionError) as err:
        Extractor(client=client).extract({"title": "DE"}, "Acme", "text")
    assert err.value.kind == "truncated" and err.value.stats.output_tokens == 16000
    assert err.value.stats.cost_usd > 0


def test_extractor_reports_invalid_json_and_does_not_retry_a_refusal():
    client = FakeClient(FakeResponse("{not json"), FakeResponse('{"role_family": "nope"}'))
    with pytest.raises(ExtractionError) as err:
        Extractor(client=client).extract({"title": "DE"}, "Acme", "text")
    assert err.value.kind == "invalid" and err.value.stats.input_tokens == 8000

    client = FakeClient(FakeResponse("", "refusal"), FakeResponse(GOOD_JSON))
    with pytest.raises(ExtractionError) as err:
        Extractor(client=client).extract({"title": "DE"}, "Acme", "text")
    assert err.value.kind == "refusal" and len(client.requests) == 1


# ---------------------------------------------------------------------- worker (with fakes)


class FakeMsg:
    def __init__(self, key, value, offset=0):
        self._key, self._value, self._offset = key, value, offset

    def key(self):
        return self._key.encode() if self._key else None

    def value(self):
        return self._value if isinstance(self._value, bytes) else json.dumps(self._value).encode()

    def topic(self):
        return "jobs.raw"

    def partition(self):
        return 0

    def offset(self):
        return self._offset


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key.decode(), json.loads(value)))

    def poll(self, _):
        pass

    def flush(self, _):
        return 0


class FakePool:
    @contextmanager
    def connection(self):
        yield None


class FakeExtractor:
    def __init__(self, fail_with=None):
        self.calls = 0
        self.fail_with = fail_with

    def extract(self, job, company_name, text):
        self.calls += 1
        stats = CallStats("fake", 1000, 300, 0.00025)
        if self.fail_with:
            raise ExtractionError(self.fail_with, "nope", stats)
        return JobExtraction.model_validate(VALID), stats


class FakeEmbedder:
    def embed(self, texts):
        return [[0.0] * 384 for _ in texts]


@pytest.fixture
def db(monkeypatch):
    """In-memory stand-in for the store functions."""
    state = {"enriched": set(), "rows": {}, "closed": [], "calls": []}

    def upsert(conn, event, text, ex, vec, stats, version):
        state["rows"][event["job_key"]] = text
        state["enriched"].add((event["job_key"], event["fingerprint"], version))

    monkeypatch.setattr(
        store, "already_enriched", lambda c, k, f, v: (k, f, v) in state["enriched"]
    )
    monkeypatch.setattr(store, "reopen", lambda c, k: None)
    monkeypatch.setattr(store, "upsert_job", upsert)
    monkeypatch.setattr(store, "mark_closed", lambda c, k, at: state["closed"].append(k))
    monkeypatch.setattr(
        store, "log_call", lambda c, k, f, v, s, st, e=None: state["calls"].append(s)
    )
    return state


def event(i, event_type="created", fp="fp1"):
    return {
        "event_type": event_type,
        "job_key": f"greenhouse:acme:{i}",
        "fingerprint": fp if event_type != "closed" else None,
        "company": {"id": 1, "name": "Acme"},
        "job": None
        if event_type == "closed"
        else {"title": "Data Engineer", "description_html": "<p>Build</p>"},
    }


def make_worker(extractor=None):
    producer = FakeProducer()
    w = EnrichmentWorker(FakePool(), extractor or FakeExtractor(), FakeEmbedder(), producer, 4)
    return w, producer


def test_created_job_is_extracted_stored_and_published(db):
    w, producer = make_worker()
    w.process_batch([FakeMsg("greenhouse:acme:1", event(1))])
    assert db["rows"]["greenhouse:acme:1"] == "Build"
    assert db["calls"] == ["ok"]
    [(topic, key, value)] = producer.sent
    assert topic == worker.TOPIC_OUT and value["event_type"] == "enriched"


def test_redelivered_message_does_not_call_the_llm_again(db):
    ex = FakeExtractor()
    w, _ = make_worker(ex)
    msg = FakeMsg("greenhouse:acme:1", event(1))
    w.process_batch([msg])
    w.process_batch([msg])  # Kafka redelivery after a crash
    assert ex.calls == 1 and w.counts["skipped_duplicate"] == 1


def test_updated_posting_is_extracted_again(db):
    ex = FakeExtractor()
    w, _ = make_worker(ex)
    w.process_batch([FakeMsg("k", event(1, fp="fp1"))])
    w.process_batch([FakeMsg("k", event(1, "updated", fp="fp2"))])
    assert ex.calls == 2


def test_closed_event_marks_job_closed(db):
    w, producer = make_worker()
    w.process_batch([FakeMsg("greenhouse:acme:1", event(1, "closed"))])
    assert db["closed"] == ["greenhouse:acme:1"]
    assert producer.sent[0][2]["event_type"] == "closed"


def test_llm_failure_goes_to_dlq_and_is_logged(db):
    w, producer = make_worker(FakeExtractor(fail_with="refusal"))
    w.process_batch([FakeMsg("greenhouse:acme:1", event(1))])
    [(topic, key, value)] = producer.sent
    assert topic == worker.TOPIC_DLQ and value["error_kind"] == "refusal"
    assert value["event"]["job_key"] == key == "greenhouse:acme:1"
    assert db["calls"] == ["refusal"]


def test_unparseable_message_goes_to_dlq(db):
    w, producer = make_worker()
    w.process_batch([FakeMsg(None, b"{not json")])
    [(topic, _, value)] = producer.sent
    assert topic == worker.TOPIC_DLQ and value["error_kind"] == "bad_message"
    assert value["raw_value"] == "{not json"


def test_infrastructure_errors_stop_the_batch(db, monkeypatch):
    def db_down(*a):
        raise ConnectionError("postgres down")

    monkeypatch.setattr(store, "already_enriched", db_down)
    w, producer = make_worker()
    with pytest.raises(ConnectionError):  # -> offsets not committed -> retried later
        w.process_batch([FakeMsg("k", event(1))])
    assert producer.sent == []  # nothing sent to the DLQ for an outage


def test_group_by_key_keeps_per_job_order():
    msgs = [FakeMsg("a", {}, 0), FakeMsg("b", {}, 1), FakeMsg("a", {}, 2)]
    groups = group_by_key(msgs)
    assert [m.offset() for m in groups["a"]] == [0, 2] and len(groups) == 2


# ---------------------------------------------------------------------- eval scoring


def test_eval_scoring_skips_unlabeled_and_scores_skills():
    from evals.extraction.score import score

    labels = [
        {
            "job_key": "k1",
            "label": {
                "seniority": "senior",
                "years_min": 5,
                "visa_sponsorship": "?",  # not labeled yet -> skipped
                "required_skills": ["Python", "postgres", "Kafka"],
            },
        }
    ]
    preds = {
        "k1": {
            "seniority": "senior",
            "years_min": 3,
            "visa_sponsorship": "no",
            "required_skills": ["python", "PostgreSQL", "Spark"],
        }
    }
    r = score(labels, preds)
    assert r["accuracy"]["seniority"] == (1.0, 1)
    assert r["accuracy"]["years_min"] == (0.0, 1)
    assert "visa_sponsorship" not in r["accuracy"]
    assert round(r["skills"]["precision"], 3) == round(2 / 3, 3)  # Python + PostgreSQL right
