"""Endpoints for the personal side of JobRadar: resume, preferences and matches."""

import logging
import os
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel

from agent import applications, matching, tailor
from agent import profile as profiles
from agent import resume as resumes
from agent.llm import LLMError
from enrichment import store as llm_log

from .deps import Conn, embedder, llm, producer

router = APIRouter(prefix="/api")
LLM = Annotated[object, Depends(llm)]
Embed = Annotated[object, Depends(embedder)]

MAX_PDF_BYTES = 5 * 1024 * 1024


def require_resume(conn) -> dict:
    resume = resumes.load_active(conn)
    if not resume:
        raise HTTPException(409, "Upload a resume first.")
    return resume


def resume_summary(resume: dict) -> dict:
    return {
        "id": resume["id"],
        "filename": resume["filename"],
        "uploaded_at": resume["created_at"],
        "years_experience": resume["years_experience"],
        "skills": resume["skills"],
        "profile": resume["parsed"],
        "lines": resume["lines"],
    }


@router.post("/resume")
def upload_resume(file: UploadFile, conn: Conn, model: LLM, embed: Embed):
    """Upload a PDF resume: extract the text, have Claude structure it, embed it, store it."""
    pdf = file.file.read(MAX_PDF_BYTES + 1)
    if len(pdf) > MAX_PDF_BYTES:
        raise HTTPException(413, "The PDF is larger than 5 MB.")
    if not pdf.startswith(b"%PDF"):
        raise HTTPException(415, "Please upload a PDF file.")
    text = resumes.pdf_to_text(pdf)
    if len(text) < 200:
        raise HTTPException(422, "No text found in this PDF. Is it a scanned image?")
    try:
        parsed, stats = resumes.parse_resume(model, text)
    except LLMError as exc:
        llm_log.log_call(conn, "resume", "", "resume-v1", exc.kind, exc.stats, str(exc), "resume")
        conn.commit()
        raise HTTPException(502, f"Could not read the resume: {exc}") from exc
    [vector] = embed.embed([resumes.embedding_text(parsed)])
    resume_id = resumes.store(conn, file.filename or "resume.pdf", pdf, text, parsed, vector)
    llm_log.log_call(conn, f"resume:{resume_id}", "", "resume-v1", "ok", stats, None, "resume")
    return resume_summary(resumes.load_active(conn))


@router.get("/resume")
def get_resume(conn: Conn):
    return resume_summary(require_resume(conn))


@router.get("/resume/file")
def get_resume_file(conn: Conn):
    """The original PDF, for the browser extension to attach to an application form."""
    row = conn.execute("SELECT filename, pdf FROM core.resumes WHERE is_active").fetchone()
    if not row:
        raise HTTPException(409, "Upload a resume first.")
    return Response(
        bytes(row[1]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{row[0]}"'},
    )


@router.get("/profile")
def get_profile(conn: Conn) -> profiles.Profile:
    return profiles.load(conn)


@router.put("/profile")
def put_profile(profile: profiles.Profile, conn: Conn) -> profiles.Profile:
    profiles.save(conn, profile)
    return profile


def match_json(m: matching.Match) -> dict:
    out = asdict(m)
    out["parts"] = {k: round(v, 3) for k, v in m.parts.items()}
    return out


@router.get("/matches")
def get_matches(conn: Conn, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """Open jobs ranked against the active resume, filtered by the saved preferences."""
    resume = require_resume(conn)
    found = matching.find_matches(conn, resume, profiles.load(conn), limit)
    saved = {r[0]: r[1] for r in conn.execute("SELECT job_key, status FROM core.applications")}
    return [{**match_json(m), "application_status": saved.get(m.job["job_key"])} for m in found]


# ------------------------------------------------------------------ applications

log = logging.getLogger("api")
Producer = Annotated[object, Depends(producer)]


class SaveJob(BaseModel):
    job_key: str


class ApplicationChange(BaseModel):
    status: str | None = None
    notes: str | None = None


class AppliedFromExtension(BaseModel):
    job_key: str


def load_job(conn, job_key: str) -> dict:
    cur = conn.execute(
        """SELECT j.job_key, j.title, c.name AS company_name, j.url, j.role_family, j.seniority,
                  j.required_skills, j.preferred_skills, j.description_text, j.status
           FROM core.jobs j JOIN core.companies c ON c.id = j.company_id WHERE j.job_key = %s""",
        (job_key,),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, "No such job.")
    return dict(zip([d.name for d in cur.description], row, strict=True))


def relay_events(conn, kafka) -> None:
    """Best effort: if Kafka is down the events stay in the outbox and go out next time."""
    try:
        conn.commit()  # the status change is durable before we touch Kafka
        applications.publish_pending(conn, kafka)
    except Exception as exc:  # noqa: BLE001
        log.warning("application events not published yet: %s", exc)
        conn.rollback()


def require_application(conn, application_id: int) -> dict:
    app = applications.get(conn, application_id)
    if not app:
        raise HTTPException(404, "No such application.")
    return app


@router.get("/applications")
def list_applications(conn: Conn):
    return applications.list_all(conn)


@router.post("/applications")
def save_application(body: SaveJob, conn: Conn, kafka: Producer):
    """Save (star) a job. Safe to call twice."""
    job = load_job(conn, body.job_key)
    resume = resumes.load_active(conn)
    score = None
    if resume:
        m = matching.match_one(conn, resume, profiles.load(conn), body.job_key)
        score = m.score if m else None
    app = applications.save_job(conn, job, resume["id"] if resume else None, score)
    relay_events(conn, kafka)
    return app


@router.get("/applications/{application_id}")
def get_application(application_id: int, conn: Conn):
    return require_application(conn, application_id)


@router.patch("/applications/{application_id}")
def change_application(application_id: int, body: ApplicationChange, conn: Conn, kafka: Producer):
    require_application(conn, application_id)
    if body.notes is not None:
        applications.set_notes(conn, application_id, body.notes[:5000])
    if body.status is not None:
        if body.status not in applications.STATUSES:
            raise HTTPException(422, f"status must be one of {applications.STATUSES}")
        applications.set_status(conn, application_id, body.status)
        relay_events(conn, kafka)
    return applications.get(conn, application_id)


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: int, conn: Conn):
    if not applications.delete(conn, application_id):
        raise HTTPException(404, "No such application.")


@router.post("/applications/{application_id}/package")
def build_package(application_id: int, conn: Conn, writer: LLM, request: Request):
    """Write the tailored bullets, cover letter and answers for this job, then run both
    grounding checks. Takes 20 to 60 seconds."""
    from agent.llm import StructuredLLM

    app = require_application(conn, application_id)
    resume = require_resume(conn)
    job = load_job(conn, app["job_key"])
    match = matching.match_one(conn, resume, profiles.load(conn), app["job_key"])
    verifier = StructuredLLM(os.getenv("VERIFIER_MODEL", "claude-haiku-5-5"), writer.client)
    try:
        package, stats = tailor.build_package(
            writer, verifier, resume, job, job["description_text"] or "", match
        )
    except LLMError as exc:
        llm_log.log_call(
            conn, app["job_key"], "", "tailor-v1", exc.kind, exc.stats, str(exc), "tailor"
        )
        conn.commit()
        raise HTTPException(502, f"Could not write the package: {exc}") from exc
    for purpose, s in zip(("tailor", "verify"), stats, strict=True):
        llm_log.log_call(conn, app["job_key"], "", "tailor-v1", "ok", s, None, purpose)
    package["cost_usd"] = round(sum(s.cost_usd for s in stats), 4)
    applications.save_package(conn, application_id, package, writer.model)
    return applications.get(conn, application_id)


@router.get("/insights")
def get_insights(conn: Conn):
    return applications.insights(conn)


# ------------------------------------------------------------------ browser extension


@router.get("/extension/lookup")
def extension_lookup(url: Annotated[str, Query(max_length=2000)], conn: Conn):
    """Everything the extension needs for the application page at `url`: which job it is,
    the saved package (if any) and the standard answers. It never returns anything that
    would submit a form; the extension only fills fields."""
    exact, pattern = applications.job_key_from_url(url)
    job_key = exact
    if not job_key and pattern:
        row = conn.execute(
            "SELECT job_key FROM core.jobs WHERE job_key LIKE %s LIMIT 1", (pattern,)
        ).fetchone()
        job_key = row[0] if row else None
    known = (
        job_key
        and conn.execute("SELECT 1 FROM core.jobs WHERE job_key = %s", (job_key,)).fetchone()
    )
    if not known:
        return {"job": None, "application": None, "profile": profiles.load(conn)}
    job = load_job(conn, job_key)
    job.pop("description_text")
    resume = resumes.load_active(conn)
    return {
        "job": job,
        "application": applications.get_by_job(conn, job_key),
        "profile": profiles.load(conn),
        "resume": {"filename": resume["filename"]} if resume else None,
    }


@router.post("/extension/applied")
def extension_applied(body: AppliedFromExtension, conn: Conn, kafka: Producer):
    """Called when the user (not the extension) clicks Submit on an application form."""
    job = load_job(conn, body.job_key)
    resume = resumes.load_active(conn)
    app = applications.save_job(conn, job, resume["id"] if resume else None, None)
    app = applications.set_status(conn, app["id"], "applied", source="extension")
    relay_events(conn, kafka)
    return app
