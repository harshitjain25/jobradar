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
export function useApi<T>(url: string | null): State<T> {
  // `answered` remembers which URL the stored data belongs to; if it is not the URL we
  // want now, a request is still in flight.
  const [result, setResult] = useState<{ answered: string | null; data: T | null; error: string | null }>({
    answered: null,
    data: null,
    error: null,
  });

  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    fetch(url, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`The API answered ${res.status}`);
        return res.json() as Promise<T>;
      })
      .then((data) => setResult({ answered: url, data, error: null }))
      .catch((err: Error) => {
        if (err.name !== "AbortError") setResult({ answered: url, data: null, error: err.message });
      });
    return () => controller.abort(); // a newer filter choice cancels the older request
  }, [url]);

  return { data: result.data, error: result.error, loading: url !== null && result.answered !== url };
}
