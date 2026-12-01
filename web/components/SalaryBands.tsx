"use client";

import { useState } from "react";
import type { SalaryBand } from "@/lib/api";
import { count, label, money } from "@/lib/format";

/** One row per level: a bar from the 25th to the 75th percentile with a tick at the median.
 *  All rows share one dollar scale that starts at zero, so they can be compared. */
export function SalaryBands({ bands }: { bands: SalaryBand[] }) {
  const [hover, setHover] = useState<string | null>(null);
  const max = Math.ceil(Math.max(...bands.map((b) => b.p75_usd)) / 50000) * 50000;
  const pos = (usd: number) => `${(usd / max) * 100}%`;
  const ticks = [0, max / 2, max];

  return (
    <div className="salary">
      <div className="legend">
        <span>
          <i className="key-range" /> Middle half of postings (25th to 75th percentile)
        </span>
        <span>
          <i className="key-tick" /> Median
        </span>
      </div>
      <ul className="bars">
        {bands.map((b) => (
          <li
            key={b.seniority}
            className="bar-row static"
            tabIndex={0}
            onPointerEnter={() => setHover(b.seniority)}
            onPointerLeave={() => setHover(null)}
            onFocus={() => setHover(b.seniority)}
            onBlur={() => setHover(null)}
          >
            <span className="bar-name">{label(b.seniority)}</span>
            <span className="bar-track">
              <span
                className="range-fill"
                style={{ left: pos(b.p25_usd), width: `${((b.p75_usd - b.p25_usd) / max) * 100}%` }}
              />
              <span className="range-median" style={{ left: pos(b.p50_usd) }} />
            </span>
            <span className="bar-value">{money(b.p50_usd)}</span>
            <span className="bar-change">{count(b.jobs)} jobs</span>
            {hover === b.seniority && (
              <span className="tooltip" role="status">
                <strong>{money(b.p50_usd)}</strong> median
                <br />
                <strong>
                  {money(b.p25_usd)} to {money(b.p75_usd)}
                </strong>{" "}
                for the middle half of {count(b.jobs)} postings
              </span>
            )}
          </li>
        ))}
      </ul>
      <div className="bar-row axis-row" aria-hidden="true">
        <span />
        <span className="scale">
          {ticks.map((t) => (
            <span key={t} style={{ left: pos(t) }}>
              {money(t)}
            </span>
          ))}
        </span>
        <span />
        <span />
      </div>
    </div>
  );
}
