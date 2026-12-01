const LABELS: Record<string, string> = {
  software_engineering: "Software engineering",
  ml_ai_engineering: "ML / AI engineering",
  data_engineering: "Data engineering",
  data_science: "Data science",
  data_analytics: "Data analytics",
  devops_sre_infra: "DevOps / SRE / infra",
  solutions_forward_deployed: "Solutions / forward deployed",
  qa_test: "QA / test",
  product_management: "Product management",
  customer_success_support: "Customer success / support",
  finance_legal_hr: "Finance / legal / HR",
  new_grad_friendly: "New-grad friendly (0–1 years)",
  new_grad: "New grad",
  staff_principal: "Staff / principal",
  director_plus: "Director and above",
};

/** "data_engineering" -> "Data engineering" */
export function label(value: string): string {
  if (LABELS[value]) return LABELS[value];
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const count = (n: number) => n.toLocaleString("en-US");

/** 0.2591 -> "26%";  0.004 -> "0.4%" */
export function percent(share: number | null): string {
  if (share === null) return "–";
  const p = share * 100;
  return `${p >= 10 || p === 0 ? Math.round(p) : p.toFixed(1)}%`;
}

/** 185500 -> "$186K" */
export function money(usd: number | null): string {
  if (usd === null) return "–";
  return usd >= 1000 ? `$${Math.round(usd / 1000)}K` : `$${usd}`;
}

/** Change in share, in percentage points: 0.26 vs 0.30 -> "−4 pts" */
export function pointChange(now: number, before: number | null): string {
  if (before === null) return "";
  const diff = Math.round((now - before) * 100);
  if (diff === 0) return "no change";
  return `${diff > 0 ? "+" : "−"}${Math.abs(diff)} pts`;
}

export function monthLabel(isoDate: string, withYear = false): string {
  const d = new Date(`${isoDate.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-US", {
    month: "short",
    ...(withYear ? { year: "numeric" } : {}),
    timeZone: "UTC",
  });
}

export function dayLabel(isoDate: string): string {
  const d = new Date(`${isoDate.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}
