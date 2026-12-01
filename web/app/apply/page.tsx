"use client";

import Link from "next/link";
import { useState } from "react";
import { Card } from "@/components/Card";
import { type Application, type Flag, type Resume, send, useApi } from "@/lib/api";
import { label } from "@/lib/format";

export default function ApplyQueue() {
  const [version, setVersion] = useState(0);
  const list = useApi<Application[]>("/api/applications", version);
  const resume = useApi<Resume>("/api/resume");
  const queue = list.data?.filter((a) => a.status === "saved") ?? [];
  const [picked, setPicked] = useState<number | null>(null);
  const currentId = picked ?? queue[0]?.id ?? null;
  const detail = useApi<Application>(currentId ? `/api/applications/${currentId}` : null, version);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<unknown>) {
    setWorking(true);
    setError(null);
    try {
      await action();
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWorking(false);
    }
  }

  const app = detail.data;
  const pkg = app?.package;
  const lines = resume.data?.lines ?? [];

  return (
    <main>
      <header className="top">
        <h1>Apply queue</h1>
        <p>
          Jobs you saved. For each one JobRadar writes a tailored package and checks every claim
          against your resume. You review it, the extension fills the form, and you click Submit.
        </p>
      </header>
      {error && <p className="caution">{error}</p>}
      {list.data && queue.length === 0 && (
        <p className="notice">
          Nothing in the queue. Save jobs from your <Link href="/matches">matches</Link>.
        </p>
      )}

      {queue.length > 0 && (
        <div className="split">
          <ul className="queue" aria-label="Saved jobs">
            {queue.map((a) => (
              <li key={a.id}>
                <button type="button" className={a.id === currentId ? "selected" : undefined} onClick={() => setPicked(a.id)}>
                  <strong>{a.title}</strong>
                  <span className="sub">
                    {a.company_name}
                    {a.match_score !== null && ` · ${Math.round(a.match_score)} match`}
                  </span>
                  <span className="sub">
                    {a.has_package
                      ? a.flagged_claims
                        ? `Package ready · ${a.flagged_claims} to review`
                        : "Package ready · all claims supported"
                      : "No package yet"}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          {app && (
            <div className={`stack${detail.loading ? " dim" : ""}`}>
              <Card
                title={`${app.title} at ${app.company_name}`}
                subtitle={[app.seniority && label(app.seniority), app.role_family && label(app.role_family)].filter(Boolean).join(" · ")}
              >
                <div className="actions">
                  <button type="button" className="button" disabled={working} onClick={() => run(() => send("POST", `/api/applications/${app.id}/package`))}>
                    {working ? "Working (up to a minute)…" : pkg ? "Write the package again" : "Write tailored package"}
                  </button>
                  {app.url && (
                    <a className="button quiet" href={app.url} target="_blank" rel="noreferrer">
                      Open application page
                    </a>
                  )}
                  <button type="button" className="button quiet" disabled={working} onClick={() => run(() => send("PATCH", `/api/applications/${app.id}`, { status: "applied" }))}>
                    Mark as applied
                  </button>
                  <button type="button" className="button quiet" disabled={working} onClick={() => run(async () => { await send("DELETE", `/api/applications/${app.id}`); setPicked(null); })}>
                    Remove
                  </button>
                </div>
                {pkg && (
                  <>
                    <p className="summary">{pkg.fit_summary}</p>
                    <p className={`verdict ${pkg.grounding.flagged ? "warn" : "good"}`}>
                      {pkg.grounding.flagged
                        ? `⚠ ${pkg.grounding.flagged} of ${pkg.grounding.claims} passages need your review before you use them.`
                        : `✓ All ${pkg.grounding.claims} passages are supported by your resume.`}
                    </p>
                    {pkg.gaps.length > 0 && (
                      <>
                        <h3>Gaps to be ready for</h3>
                        <ul className="notes">
                          {pkg.gaps.map((g) => (
                            <li key={g}>{g}</li>
                          ))}
                        </ul>
                      </>
                    )}
                  </>
                )}
              </Card>

              {pkg && (
                <>
                  <Card title="Tailored resume bullets" subtitle="Your own bullets, reworded to lead with what this job asks for.">
                    {pkg.tailored_bullets.map((b) => (
                      <Passage key={b.text} text={b.text} sources={b.source_lines} flags={b.flags} lines={lines} />
                    ))}
                  </Card>
                  <Card title="Cover letter">
                    <CopyButton text={pkg.cover_letter.map((p) => p.text).join("\n\n")} />
                    {pkg.cover_letter.map((p) => (
                      <Passage key={p.text} text={p.text} sources={p.source_lines} flags={p.flags} lines={lines} />
                    ))}
                  </Card>
                  <Card title="Answers to common questions">
                    {pkg.answers.map((a) => (
                      <div key={a.question}>
                        <h3>{a.question}</h3>
                        <Passage text={a.answer} sources={a.source_lines} flags={a.flags} lines={lines} />
                      </div>
                    ))}
                  </Card>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </main>
  );
}

/** One generated passage with its evidence: any flags, and the resume lines it cites. */
function Passage({ text, sources, flags, lines }: { text: string; sources: number[]; flags: Flag[]; lines: string[] }) {
  return (
    <div className={`passage${flags.length ? " flagged" : ""}`}>
      <p>{text}</p>
      {flags.map((f) => (
        <p key={f.kind + f.message} className="flag">
          ⚠ {f.kind === "verifier" ? `Second check: ${f.message}` : f.message}
        </p>
      ))}
      <div className="passage-foot">
        {sources.length > 0 && (
          <details>
            <summary>
              Based on {sources.length} resume {sources.length === 1 ? "line" : "lines"}
            </summary>
            <ul>
              {sources.map((n) => (
                <li key={n}>
                  <span className="line-no">{n}</span> {lines[n - 1] ?? "(line not found)"}
                </li>
              ))}
            </ul>
          </details>
        )}
        <CopyButton text={text} />
      </div>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="link-button"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
    >
      {copied ? "Copied" : "Copy"}
    </button>
  );
}
