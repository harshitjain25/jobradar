"use client";

import Link from "next/link";
import { useState } from "react";
import { type Application, type Match, send, useApi } from "@/lib/api";
import { dayLabel, label } from "@/lib/format";

export default function Matches() {
  const [version, setVersion] = useState(0);
  const matches = useApi<Match[]>("/api/matches?limit=60", version);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function save(jobKey: string) {
    setBusy(jobKey);
    setError(null);
    try {
      await send<Application>("POST", "/api/applications", { job_key: jobKey });
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <main>
      <header className="top">
        <h1>Matches</h1>
        <p>
          Open jobs ranked against your resume: 45% how close the job is to your background, 35%
          required skills you have, 20% experience level. Filters come from your{" "}
          <Link href="/profile">profile</Link>.
        </p>
      </header>

      {matches.error && (
        <p className="notice">
          {matches.error.includes("409") ? (
            <>
              Upload a resume on the <Link href="/profile">profile page</Link> to see matches.
            </>
          ) : (
            <>Could not load matches: {matches.error}. Is `make api` running?</>
          )}
        </p>
      )}
      {error && <p className="caution">{error}</p>}
      {matches.data?.length === 0 && <p className="notice">No open job passes your filters.</p>}

      <ol className={`match-list${matches.loading ? " dim" : ""}`}>
        {matches.data?.map((m) => (
          <li key={m.job.job_key} className="card match">
            <div className="score" title="Match score out of 100">
              <strong>{m.score}</strong>
              <span>match</span>
            </div>
            <div className="match-body">
              <h2>
                <a href={m.job.url} target="_blank" rel="noreferrer">
                  {m.job.title}
                </a>
              </h2>
              <p className="subtitle">
                {m.job.company_name} · {label(m.job.seniority)} · {label(m.job.role_family)}
                {m.job.remote_policy !== "unspecified" && ` · ${label(m.job.remote_policy)}`} ·
                posted {dayLabel(m.job.posted_at)}
              </p>
              {m.job.summary && <p className="summary">{m.job.summary}</p>}
              <SkillRow name="You have" skills={m.matched_required} kind="have" />
              <SkillRow name="Missing" skills={m.missing_required} kind="missing" />
              <SkillRow name="Nice-to-haves you have" skills={m.matched_preferred} kind="have" />
              {m.notes.length > 0 && (
                <ul className="notes">
                  {m.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              )}
            </div>
            <div className="match-actions">
              {m.application_status ? (
                <Link className="button quiet" href="/apply">
                  {label(m.application_status)} ✓
                </Link>
              ) : (
                <button
                  type="button"
                  className="button"
                  disabled={busy === m.job.job_key}
                  onClick={() => save(m.job.job_key)}
                >
                  {busy === m.job.job_key ? "Saving…" : "Save to queue"}
                </button>
              )}
            </div>
          </li>
        ))}
      </ol>
    </main>
  );
}

function SkillRow({ name, skills, kind }: { name: string; skills: string[]; kind: "have" | "missing" }) {
  if (skills.length === 0) return null;
  return (
    <p className="skill-row">
      <span className="skill-row-name">{name}</span>
      {skills.map((s) => (
        <span key={s} className={`chip ${kind}`}>
          {kind === "missing" ? "✕ " : "✓ "}
          {s}
        </span>
      ))}
    </p>
  );
}
