"use client";

import { useEffect, useState } from "react";

// ---- Shapes returned by the FastAPI endpoints (api/main.py) ----

export type Meta = {
  role_families: { role_family: string; open_jobs: number }[];
  levels: string[];
  last_collected_at: string;
  newest_posting_at: string;
};

export type Overview = {
  open_jobs: number;
  companies: number;
  posted_last_30d: number;
  new_grad_friendly: number;
  sponsors: number;
  no_sponsorship: number;
  with_salary: number;
  median_salary_usd: number | null;
};

export type Skill = {
  skill: string;
  jobs_now: number;
  jobs_before: number;
  share_now: number;
  share_before: number | null;
};

export type Skills = { days: number; jobs_now: number; jobs_before: number; skills: Skill[] };

export type TrendPoint = { posted_month: string; jobs: number; share_of_jobs: number };

export type SalaryBand = {
  seniority: string;
  jobs: number;
  p25_usd: number;
  p50_usd: number;
  p75_usd: number;
};

export type Company = {
  company_name: string;
  open_jobs: number;
  new_grad_friendly_jobs: number;
  intern_jobs: number;
  sponsors_jobs: number;
  no_sponsorship_jobs: number;
  median_salary_usd: number | null;
};

export type Sponsorship = {
  role_family: string;
  open_jobs: number;
  sponsors: number;
  no_sponsorship: number;
  not_stated: number;
  sponsor_rate_when_stated: number | null;
};

export type Job = {
  job_key: string;
  title: string;
  company_name: string;
  seniority: string;
  remote_policy: string;
  visa_sponsorship: string;
  new_grad_friendly: boolean;
  salary_min_usd: number | null;
  salary_max_usd: number | null;
  posted_date: string;
  url: string;
};

export type Params = Record<string, string | number | boolean | null | undefined>;

export function toQuery(params: Params): string {
  const q = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "" && value !== false) {
      q.set(key, String(value));
    }
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

type State<T> = { data: T | null; error: string | null; loading: boolean };

/** Fetch JSON whenever the URL changes. While a new request is in flight the previous
 *  data stays on screen (shown dimmed), so the page never jumps or flashes empty. */
export function useApi<T>(url: string | null, version = 0): State<T> {
  // `answered` remembers which URL the stored data belongs to; if it is not the URL we
  // want now, a request is still in flight.
  const [result, setResult] = useState<{ answered: string | null; data: T | null; error: string | null }>({
    answered: null,
    data: null,
    error: null,
  });

  // `version` lets a page ask for the same URL again after it changed something.
  const key = `${url}#${version}`;

  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    fetch(url, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`The API answered ${res.status}`);
        return res.json() as Promise<T>;
      })
      .then((data) => setResult({ answered: key, data, error: null }))
      .catch((err: Error) => {
        if (err.name !== "AbortError") setResult({ answered: key, data: null, error: err.message });
      });
    return () => controller.abort(); // a newer filter choice cancels the older request
  }, [url, key]);

  return { data: result.data, error: result.error, loading: url !== null && result.answered !== key };
}

/** Send a change to the API (POST / PUT / PATCH / DELETE). Throws with the API's own message. */
export async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData;
  const res = await fetch(url, {
    method,
    headers: body && !isForm ? { "Content-Type": "application/json" } : undefined,
    body: isForm ? body : body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const detail = await res.json().then((j) => j.detail).catch(() => null);
    throw new Error(typeof detail === "string" ? detail : `The API answered ${res.status}`);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

// ---- Personal side: resume, preferences, matches, applications ----

export type Profile = {
  role_families: string[];
  levels: string[];
  countries: string[];
  needs_sponsorship: boolean;
  remote_only: boolean;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  location: string;
  linkedin_url: string;
  github_url: string;
  website_url: string;
  current_company: string;
  school: string;
  degree: string;
  graduation_date: string;
  work_authorization: string;
  authorized_to_work: "" | "yes" | "no";
  earliest_start_date: string;
  salary_expectation: string;
};

export type Resume = {
  id: number;
  filename: string;
  uploaded_at: string;
  years_experience: number;
  skills: string[];
  lines: string[];
  profile: {
    name: string;
    headline: string;
    level: string;
    experience: { company: string; title: string; dates: string | null }[];
  };
};

export type Match = {
  score: number;
  parts: Record<string, number>;
  matched_required: string[];
  missing_required: string[];
  matched_preferred: string[];
  notes: string[];
  application_status: string | null;
  job: {
    job_key: string;
    title: string;
    company_name: string;
    url: string;
    seniority: string;
    role_family: string;
    remote_policy: string;
    posted_at: string;
    summary: string | null;
  };
};

export type Flag = { kind: string; message: string };
export type Sourced = { text: string; source_lines: number[]; flags: Flag[] };
export type Package = {
  fit_summary: string;
  gaps: string[];
  tailored_bullets: Sourced[];
  cover_letter: Sourced[];
  answers: { question: string; answer: string; source_lines: number[]; flags: Flag[] }[];
  grounding: { claims: number; flagged: number };
  cost_usd: number;
};

export type Application = {
  id: number;
  job_key: string;
  status: string;
  title: string;
  company_name: string;
  url: string | null;
  role_family: string | null;
  seniority: string | null;
  match_score: number | null;
  notes: string;
  saved_at: string;
  applied_at: string | null;
  status_changed_at: string;
  has_package?: boolean;
  flagged_claims?: number | null;
  needs_follow_up?: boolean;
  package?: Package | null;
};

export type RateRow = { name: string; applied: number; responded: number; rejected: number };
export type Insights = {
  totals: {
    saved_or_later: number;
    applied: number;
    responded: number;
    offers: number;
    rejected: number;
    need_follow_up: number;
    avg_score_responded: number | null;
    avg_score_rejected: number | null;
  };
  by_role_family: RateRow[];
  by_seniority: RateRow[];
  by_company: RateRow[];
};
