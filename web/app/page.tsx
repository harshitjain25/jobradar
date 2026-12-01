"use client";

import { useState } from "react";
import { Card } from "@/components/Card";
import { SalaryBands } from "@/components/SalaryBands";
import { SkillsChart } from "@/components/SkillsChart";
import { TrendChart } from "@/components/TrendChart";
import {
  type Company,
  type Job,
  type Meta,
  type Overview,
  type SalaryBand,
  type Skills,
  type Sponsorship,
  type TrendPoint,
  toQuery,
  useApi,
} from "@/lib/api";
import { count, dayLabel, label, money, percent } from "@/lib/format";

const PERIODS = [30, 60, 90];

export default function Dashboard() {
  // The filter row. Every section below reads these.
  const [roleFamily, setRoleFamily] = useState("");
  const [level, setLevel] = useState("");
  const [usOnly, setUsOnly] = useState(false);
  const [days, setDays] = useState(30);
  const [picked, setPicked] = useState<string | null>(null); // skill clicked in the chart
  const [companySort, setCompanySort] = useState<"new_grad" | "sponsors" | "open_jobs">("new_grad");

  const filters = { role_family: roleFamily, level, us_only: usOnly };
  const meta = useApi<Meta>("/api/meta");
  const overview = useApi<Overview>(`/api/overview${toQuery(filters)}`);
  const skills = useApi<Skills>(`/api/skills${toQuery({ ...filters, days, limit: 20 })}`);
  const skill = picked ?? skills.data?.skills[0]?.skill ?? null;
  const trend = useApi<TrendPoint[]>(
    skill ? `/api/skills/trend${toQuery({ skill, role_family: roleFamily })}` : null,
  );
  const jobs = useApi<Job[]>(skill ? `/api/jobs${toQuery({ ...filters, skill, limit: 10 })}` : null);
  const salaries = useApi<SalaryBand[]>(`/api/salaries${toQuery({ role_family: roleFamily })}`);
  const companies = useApi<Company[]>(
    `/api/companies${toQuery({ role_family: roleFamily, sort: companySort, limit: 12 })}`,
  );
  const sponsorship = useApi<Sponsorship[]>("/api/sponsorship");

  const roleText = roleFamily ? label(roleFamily).toLowerCase() : "all";
  const scope = [
    roleFamily ? label(roleFamily) : "All roles",
    level ? label(level) : "all levels",
    usOnly ? "US only" : "all countries",
  ].join(" · ");
  const o = overview.data;
  const stated = o ? o.sponsors + o.no_sponsorship : 0;

  return (
    <main>
      <header className="top">
        <h1>JobRadar</h1>
        <p>
          {meta.data ? count(meta.data.role_families.reduce((n, r) => n + r.open_jobs, 0)) : "…"} open jobs
          from company job boards
          {meta.data && <> · last collected {dayLabel(meta.data.last_collected_at)}</>}
        </p>
      </header>

      <form className="filters" onSubmit={(e) => e.preventDefault()}>
        <label>
          Posted in
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {PERIODS.map((d) => (
              <option key={d} value={d}>
                Last {d} days
              </option>
            ))}
          </select>
        </label>
        <label>
          Role
          <select
            value={roleFamily}
            onChange={(e) => {
              setRoleFamily(e.target.value);
              setPicked(null);
            }}
          >
            <option value="">All roles</option>
            {meta.data?.role_families.map((r) => (
              <option key={r.role_family} value={r.role_family}>
                {label(r.role_family)} ({count(r.open_jobs)})
              </option>
            ))}
          </select>
        </label>
        <label>
          Level
          <select
            value={level}
            onChange={(e) => {
              setLevel(e.target.value);
              setPicked(null);
            }}
          >
            <option value="">All levels</option>
            {meta.data?.levels.map((l) => (
              <option key={l} value={l}>
                {label(l)}
              </option>
            ))}
          </select>
        </label>
        <label className="check">
          <input type="checkbox" checked={usOnly} onChange={(e) => setUsOnly(e.target.checked)} />
          US jobs only
        </label>
      </form>

      <section className={`tiles${overview.loading ? " dim" : ""}`} aria-label="Summary">
        <Tile name="Open jobs" value={o ? count(o.open_jobs) : "…"} note={o ? `at ${count(o.companies)} companies` : ""} />
        <Tile
          name="Posted in the last 30 days"
          value={o ? count(o.posted_last_30d) : "…"}
          note={o?.open_jobs ? `${percent(o.posted_last_30d / o.open_jobs)} of open jobs` : ""}
        />
        <Tile
          name="New-grad friendly"
          value={o ? count(o.new_grad_friendly) : "…"}
          note={o?.open_jobs ? `${percent(o.new_grad_friendly / o.open_jobs)} of open jobs` : ""}
        />
        <Tile
          name="Median salary"
          value={o ? money(o.median_salary_usd) : "…"}
          note={o ? `USD per year, from ${count(o.with_salary)} postings` : ""}
        />
        <Tile
          name="Say they sponsor visas"
          value={o ? count(o.sponsors) : "…"}
          note={o ? (stated ? `${percent(o.sponsors / stated)} of the ${count(stated)} that state a policy` : "no posting states a policy") : ""}
        />
      </section>

      <div className="grid">
        <Card
          title="Most requested skills"
          subtitle={
            <>
              Share of postings that list the skill as required. {scope}. Select a skill to see its
              trend and matching jobs.
            </>
          }
          loading={skills.loading}
          error={skills.error}
          empty={skills.data?.skills.length === 0 && `No matching jobs were posted in the last ${days} days. Try a longer period.`}
        >
          {skills.data && (
            <>
              {skills.data.jobs_now < 30 && (
                <p className="caution">
                  Only {count(skills.data.jobs_now)} matching postings in this period, so these
                  shares can swing a lot. A longer period gives a steadier picture.
                </p>
              )}
              <SkillsChart data={skills.data} selected={skill} onSelect={setPicked} />
            </>
          )}
        </Card>

        <div className="stack">
          <Card
            title={skill ? `${skill} over time` : "Skill over time"}
            subtitle={`Share of each month's ${roleText === "all" ? "" : `${roleText} `}postings that mention it, required or preferred. All levels and countries. Older months only count postings that are still open.`}
            loading={trend.loading}
            error={trend.error}
            empty={trend.data?.length === 0 && "No postings mention this skill in the last 12 months."}
          >
            {trend.data && trend.data.length > 0 && skill && <TrendChart points={trend.data} skill={skill} />}
          </Card>

          <Card
            title={skill ? `Newest jobs asking for ${skill}` : "Newest jobs"}
            subtitle={scope}
            loading={jobs.loading}
            error={jobs.error}
            empty={jobs.data?.length === 0 && "No open jobs match."}
          >
            <table>
              <thead>
                <tr>
                  <th>Job</th>
                  <th>Level</th>
                  <th className="num">Pay (USD)</th>
                  <th className="num">Posted</th>
                </tr>
              </thead>
              <tbody>
                {jobs.data?.map((j) => (
                  <tr key={j.job_key}>
                    <td>
                      <a href={j.url} target="_blank" rel="noreferrer">
                        {j.title}
                      </a>
                      <span className="sub">
                        {j.company_name}
                        {j.remote_policy !== "unspecified" && ` · ${label(j.remote_policy)}`}
                        {j.visa_sponsorship === "yes" && " · Sponsors visas"}
                        {j.visa_sponsorship === "no" && " · No sponsorship"}
                      </span>
                    </td>
                    <td>{label(j.seniority)}</td>
                    <td className="num">
                      {j.salary_min_usd ? `${money(j.salary_min_usd)}–${money(j.salary_max_usd)}` : "–"}
                    </td>
                    <td className="num">{dayLabel(j.posted_date)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>

        <Card
          title="Pay by level"
          subtitle={`US dollars per year, from open US postings that state a salary. ${roleFamily ? label(roleFamily) : "All roles"}.`}
          loading={salaries.loading}
          error={salaries.error}
          empty={salaries.data?.length === 0 && "Too few postings state a salary for this role."}
        >
          {salaries.data && salaries.data.length > 0 && <SalaryBands bands={salaries.data} />}
        </Card>

        <Card
          title="Companies hiring"
          subtitle={`Open jobs per company. ${roleFamily ? label(roleFamily) : "All roles"}, all levels and countries.`}
          loading={companies.loading}
          error={companies.error}
          empty={companies.data?.length === 0 && "No company matches."}
        >
          <div className="tabs" role="group" aria-label="Sort companies by">
            {(
              [
                ["new_grad", "Most new-grad friendly"],
                ["sponsors", "Most sponsoring"],
                ["open_jobs", "Most open jobs"],
              ] as const
            ).map(([key, text]) => (
              <button key={key} type="button" aria-pressed={companySort === key} onClick={() => setCompanySort(key)}>
                {text}
              </button>
            ))}
          </div>
          <table>
            <thead>
              <tr>
                <th>Company</th>
                <th className="num">Open</th>
                <th className="num">New-grad friendly</th>
                <th className="num">Sponsors</th>
                <th className="num">No sponsorship</th>
                <th className="num">Median pay</th>
              </tr>
            </thead>
            <tbody>
              {companies.data?.map((c) => (
                <tr key={c.company_name}>
                  <td>{c.company_name}</td>
                  <td className="num">{count(c.open_jobs)}</td>
                  <td className="num">{count(c.new_grad_friendly_jobs)}</td>
                  <td className="num">{count(c.sponsors_jobs)}</td>
                  <td className="num">{count(c.no_sponsorship_jobs)}</td>
                  <td className="num">{money(c.median_salary_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card
          title="Visa sponsorship by role"
          subtitle="Most postings say nothing about visas. The rate is the share that sponsor among postings that state a policy either way. All levels and countries."
          loading={sponsorship.loading}
          error={sponsorship.error}
        >
          <table>
            <thead>
              <tr>
                <th>Role</th>
                <th className="num">Sponsor</th>
                <th className="num">Do not</th>
                <th className="num">Not stated</th>
                <th>Sponsor rate when stated</th>
              </tr>
            </thead>
            <tbody>
              {sponsorship.data?.map((s) => (
                <tr key={s.role_family} className={s.role_family === roleFamily ? "current" : undefined}>
                  <td>{label(s.role_family)}</td>
                  <td className="num">{count(s.sponsors)}</td>
                  <td className="num">{count(s.no_sponsorship)}</td>
                  <td className="num">{count(s.not_stated)}</td>
                  <td>
                    <span className="meter">
                      <span className="meter-track">
                        <span style={{ width: `${(s.sponsor_rate_when_stated ?? 0) * 100}%` }} />
                      </span>
                      {percent(s.sponsor_rate_when_stated)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </main>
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
