"use client";

import Link from "next/link";
import { useState } from "react";
import { Card } from "@/components/Card";
import { type Application, type Insights, type RateRow, send, useApi } from "@/lib/api";
import { dayLabel, label, percent } from "@/lib/format";

const COLUMNS = ["saved", "applied", "interview", "offer", "rejected"] as const;

export default function Tracker() {
  const [version, setVersion] = useState(0);
  const list = useApi<Application[]>("/api/applications", version);
  const insights = useApi<Insights>("/api/insights", version);
  const [dragging, setDragging] = useState<number | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function move(id: number, status: string) {
    setError(null);
    try {
      await send("PATCH", `/api/applications/${id}`, { status });
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const apps = list.data ?? [];
  const t = insights.data?.totals;

  return (
    <main>
      <header className="top">
        <h1>Tracker</h1>
        <p>Drag a card to another column, or use its menu. Every move is recorded as an event.</p>
      </header>
      {error && <p className="caution">{error}</p>}
      {list.data && apps.length === 0 && (
        <p className="notice">
          No applications yet. Save jobs from your <Link href="/matches">matches</Link>.
        </p>
      )}

      {t && (
        <section className="tiles" aria-label="Summary">
          <Tile name="Applied" value={String(t.applied)} note={`${t.saved_or_later} saved in total`} />
          <Tile name="Responses" value={String(t.responded)} note={t.applied ? `${percent(t.responded / t.applied)} of applications` : "interviews and offers"} />
          <Tile name="Offers" value={String(t.offers)} note={`${t.rejected} rejected`} />
          <Tile name="Need a follow-up" value={String(t.need_follow_up)} note="applied 10+ days ago, no news" />
        </section>
      )}

      <div className={`board${list.loading ? " dim" : ""}`}>
        {COLUMNS.map((status) => {
          const cards = apps.filter((a) => a.status === status);
          return (
            <section
              key={status}
              className={`column${over === status ? " over" : ""}`}
              aria-label={label(status)}
              onDragOver={(e) => {
                e.preventDefault();
                setOver(status);
              }}
              onDragLeave={() => setOver(null)}
              onDrop={() => {
                setOver(null);
                if (dragging !== null) move(dragging, status);
                setDragging(null);
              }}
            >
              <h2>
                {label(status)} <span className="count">{cards.length}</span>
              </h2>
              {cards.map((a) => (
                <article key={a.id} className="kcard" draggable onDragStart={() => setDragging(a.id)} onDragEnd={() => setDragging(null)}>
                  <strong>
                    {a.url ? (
                      <a href={a.url} target="_blank" rel="noreferrer">
                        {a.title}
                      </a>
                    ) : (
                      a.title
                    )}
                  </strong>
                  <span className="sub">
                    {a.company_name}
                    {a.match_score !== null && ` · ${Math.round(a.match_score)} match`}
                  </span>
                  <span className="sub">
                    {a.applied_at ? `Applied ${dayLabel(a.applied_at)}` : `Saved ${dayLabel(a.saved_at)}`}
                  </span>
                  {a.needs_follow_up && <span className="badge">Follow up: no news in 10+ days</span>}
                  <label className="sr-only" htmlFor={`move-${a.id}`}>
                    Move {a.title}
                  </label>
                  <select id={`move-${a.id}`} value={a.status} onChange={(e) => move(a.id, e.target.value)}>
                    {[...COLUMNS, "withdrawn"].map((s) => (
                      <option key={s} value={s}>
                        {label(s)}
                      </option>
                    ))}
                  </select>
                </article>
              ))}
            </section>
          );
        })}
      </div>

      {insights.data && insights.data.totals.applied > 0 && (
        <div className="grid insights">
          <RateTable title="Response rate by role" rows={insights.data.by_role_family} />
          <RateTable title="Response rate by level" rows={insights.data.by_seniority} />
        </div>
      )}
    </main>
  );
}

function RateTable({ title, rows }: { title: string; rows: RateRow[] }) {
  return (
    <Card title={title} subtitle="A response is an interview or an offer. Small numbers: read with care.">
      <table>
        <thead>
          <tr>
            <th>Group</th>
            <th className="num">Applied</th>
            <th className="num">Responses</th>
            <th>Response rate</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name}>
              <td>{label(r.name)}</td>
              <td className="num">{r.applied}</td>
              <td className="num">{r.responded}</td>
              <td>
                <span className="meter">
                  <span className="meter-track">
                    <span style={{ width: `${(r.responded / r.applied) * 100}%` }} />
                  </span>
                  {percent(r.responded / r.applied)}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function Tile({ name, value, note }: { name: string; value: string; note: string }) {
  return (
    <div className="tile">
      <span className="tile-name">{name}</span>
      <span className="tile-value">{value}</span>
      <span className="tile-note">{note}</span>
    </div>
  );
}
