"""SQL for the dashboard. Every query reads the dbt-built tables in the `analytics` schema.

User input never goes into the SQL text: filters are checked against fixed lists in main.py
and passed as query parameters (%(name)s).
"""


def job_filters(
    role_family: str | None,
    level: str | None,
    us_only: bool,
    visa: str | None = None,
) -> tuple[str, dict]:
    """Build the WHERE clause shared by fct_jobs and fct_job_skills (same column names)."""
    where, params = ["status = 'open'"], {}
    if role_family:
        where.append("role_family = %(role_family)s")
        params["role_family"] = role_family
    if level == "new_grad_friendly":
        where.append("new_grad_friendly")
    elif level:
        where.append("seniority = %(level)s")
        params["level"] = level
    if us_only:
        where.append("is_us")
    if visa == "sponsors":
        where.append("visa_sponsorship = 'yes'")
    elif visa == "not_ruled_out":
        where.append("visa_sponsorship <> 'no'")
    return " AND ".join(where), params


def rows(conn, sql: str, params: dict | None = None) -> list[dict]:
    cur = conn.execute(sql, params or {})
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def meta(conn) -> dict:
    families = rows(
        conn,
        "SELECT role_family, count(*) AS open_jobs FROM analytics.fct_jobs "
        "WHERE status = 'open' GROUP BY 1 ORDER BY 2 DESC",
    )
    [fresh] = rows(
        conn,
        "SELECT max(first_seen_at) AS last_collected_at, max(posted_at) AS newest_posting_at "
        "FROM analytics.fct_jobs",
    )
    return {"role_families": families, **fresh}


def overview(conn, where: str, params: dict) -> dict:
    [row] = rows(
        conn,
        f"""
        SELECT count(*)                                                    AS open_jobs,
               count(DISTINCT company_id)                                  AS companies,
               count(*) FILTER (WHERE posted_at > now() - interval '30 days') AS posted_last_30d,
               count(*) FILTER (WHERE new_grad_friendly)                   AS new_grad_friendly,
               count(*) FILTER (WHERE visa_sponsorship = 'yes')            AS sponsors,
               count(*) FILTER (WHERE visa_sponsorship = 'no')             AS no_sponsorship,
               count(salary_mid_usd)                                       AS with_salary,
               (percentile_cont(0.5) WITHIN GROUP (ORDER BY salary_mid_usd))::int
                                                                           AS median_salary_usd
        FROM analytics.fct_jobs WHERE {where}
        """,
        params,
    )
    return row


def top_skills(conn, where: str, params: dict, days: int, limit: int, required_only: bool):
    """Top skills in the last `days` days next to the `days` before that.

    A share is "postings that ask for the skill / all matching postings in that window",
    so the two windows can be compared even though they hold different numbers of jobs."""
    skill_filter = "AND is_required" if required_only else ""
    p = {**params, "days": days, "limit": limit}
    window = """CASE WHEN posted_at > now() - make_interval(days => %(days)s) THEN 'now'
                     WHEN posted_at > now() - make_interval(days => 2 * %(days)s) THEN 'before'
                END"""
    [totals] = rows(
        conn,
        f"""
        SELECT count(*) FILTER (WHERE w = 'now') AS jobs_now,
               count(*) FILTER (WHERE w = 'before') AS jobs_before
        FROM (SELECT {window} AS w FROM analytics.fct_jobs WHERE {where}) t
        """,
        p,
    )
    skills = rows(
        conn,
        f"""
        SELECT skill,
               count(*) FILTER (WHERE w = 'now')    AS jobs_now,
               count(*) FILTER (WHERE w = 'before') AS jobs_before
        FROM (SELECT skill, {window} AS w FROM analytics.fct_job_skills
              WHERE {where} {skill_filter}) t
        WHERE w IS NOT NULL
        GROUP BY skill
        HAVING count(*) FILTER (WHERE w = 'now') > 0
        ORDER BY jobs_now DESC, skill
        LIMIT %(limit)s
        """,
        p,
    )
    for s in skills:
        s["share_now"] = share(s["jobs_now"], totals["jobs_now"])
        s["share_before"] = share(s["jobs_before"], totals["jobs_before"])
    return {"days": days, **totals, "skills": skills}


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def skill_trend(conn, skill: str, role_family: str | None, months: int) -> list[dict]:
    """Monthly share of postings that mention one skill (from the dbt monthly mart).
    The current month is left out: a few days of postings would look like a sudden change."""
    family = "AND role_family = %(role_family)s" if role_family else ""
    return rows(
        conn,
        f"""
        SELECT posted_month,
               sum(mentioned_jobs)::int AS jobs,
               round(sum(mentioned_jobs) / sum(jobs_in_month), 4)::float AS share_of_jobs
        FROM analytics.mart_skill_demand_monthly
        WHERE lower(skill) = lower(%(skill)s) {family}
          AND posted_month >= date_trunc('month', now()) - make_interval(months => %(months)s)
          AND posted_month < date_trunc('month', now())  -- complete months only
        GROUP BY posted_month ORDER BY posted_month
        """,
        {"skill": skill, "role_family": role_family, "months": months},
    )


def salary_bands(conn, role_family: str | None) -> list[dict]:
    return rows(
        conn,
        """
        SELECT seniority, jobs, p25_usd, p50_usd, p75_usd
        FROM analytics.mart_salary_bands WHERE role_family = %(rf)s
        ORDER BY array_position(ARRAY['intern','new_grad','junior','mid','senior',
                 'staff_principal','manager','director_plus'], seniority)
        """,
        {"rf": role_family or "all"},
    )


COMPANY_SORTS = {
    "new_grad": "new_grad_friendly_jobs",
    "sponsors": "sponsors_jobs",
    "open_jobs": "open_jobs",
}


def companies(conn, role_family: str | None, sort: str, limit: int) -> list[dict]:
    column = COMPANY_SORTS[sort]  # fixed list above, never user text
    return rows(
        conn,
        f"""
        SELECT company_name, open_jobs, new_grad_friendly_jobs, intern_jobs, sponsors_jobs,
               no_sponsorship_jobs, median_salary_usd, latest_posting_at
        FROM analytics.mart_company_hiring
        WHERE role_family = %(rf)s AND {column} > 0
        ORDER BY {column} DESC, open_jobs DESC, company_name
        LIMIT %(limit)s
        """,
        {"rf": role_family or "all", "limit": limit},
    )


def sponsorship(conn) -> list[dict]:
    return rows(
        conn,
        """
        SELECT role_family, open_jobs, sponsors, no_sponsorship, not_stated,
               sponsor_rate_when_stated::float AS sponsor_rate_when_stated
        FROM analytics.mart_sponsorship ORDER BY open_jobs DESC
        """,
    )


def latest_jobs(conn, where: str, params: dict, skill: str | None, limit: int) -> list[dict]:
    skill_join = ""
    if skill:
        skill_join = (
            "AND job_key IN (SELECT job_key FROM analytics.fct_job_skills "
            "WHERE lower(skill) = lower(%(skill)s))"
        )
    return rows(
        conn,
        f"""
        SELECT job_key, title, company_name, seniority, role_family, remote_policy,
               visa_sponsorship, new_grad_friendly, salary_min_usd, salary_max_usd,
               posted_date, url
        FROM analytics.fct_jobs
        WHERE {where} {skill_join}
        ORDER BY posted_at DESC
        LIMIT %(limit)s
        """,
        {**params, "skill": skill, "limit": limit},
    )
