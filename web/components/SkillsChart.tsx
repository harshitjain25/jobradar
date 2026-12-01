"use client";

import { useState } from "react";
import type { Skills } from "@/lib/api";
import { count, percent, pointChange } from "@/lib/format";

type Props = {
  data: Skills;
  selected: string | null;
  onSelect: (skill: string) => void;
};

/** Horizontal bars: share of postings asking for each skill in the current window.
 *  A small dot on the same scale marks the share in the window before, so a bar that
 *  ends past its dot means the skill is asked for more often now. */
export function SkillsChart({ data, selected, onSelect }: Props) {
  const [hover, setHover] = useState<string | null>(null);
  const max = Math.max(...data.skills.flatMap((s) => [s.share_now, s.share_before ?? 0]), 0.01);
  const width = (share: number) => `${(share / max) * 100}%`;
  const hasBefore = data.jobs_before > 0;

  return (
    <div>
      <div className="legend">
        <span>
          <i className="key-bar" /> Last {data.days} days ({count(data.jobs_now)} postings)
        </span>
        {hasBefore && (
          <span>
            <i className="key-dot" /> {data.days} days before ({count(data.jobs_before)} postings)
          </span>
        )}
      </div>
      <ol className="bars">
        {data.skills.map((s) => {
          const active = hover === s.skill;
          return (
            <li key={s.skill}>
              <button
                type="button"
                className={`bar-row${selected === s.skill ? " selected" : ""}`}
                aria-pressed={selected === s.skill}
                onClick={() => onSelect(s.skill)}
                onPointerEnter={() => setHover(s.skill)}
                onPointerLeave={() => setHover(null)}
                onFocus={() => setHover(s.skill)}
                onBlur={() => setHover(null)}
              >
                <span className="bar-name">{s.skill}</span>
                <span className="bar-track">
                  <span className="bar-fill" style={{ width: width(s.share_now) }} />
                  {hasBefore && s.share_before !== null && (
                    <span className="bar-dot" style={{ left: width(s.share_before) }} />
                  )}
                </span>
                <span className="bar-value">{percent(s.share_now)}</span>
                <span className="bar-change">{pointChange(s.share_now, s.share_before)}</span>
                {active && (
                  <span className="tooltip" role="status">
                    <strong>{percent(s.share_now)}</strong> of postings in the last {data.days}{" "}
                    days ({count(s.jobs_now)} of {count(data.jobs_now)})
                    {hasBefore && (
                      <>
                        <br />
                        <strong>{percent(s.share_before)}</strong> in the {data.days} days before (
                        {count(s.jobs_before)} of {count(data.jobs_before)})
                      </>
                    )}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
