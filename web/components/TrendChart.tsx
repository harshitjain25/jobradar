"use client";

import { useState } from "react";
import type { TrendPoint } from "@/lib/api";
import { count, monthLabel, percent } from "@/lib/format";

const W = 560;
const H = 200;
const PAD = { top: 16, right: 48, bottom: 28, left: 40 };

/** Round the top of the axis up to a clean number: 0.283 -> 0.3, 0.07 -> 0.08 */
function niceMax(value: number): number {
  const step = value > 0.5 ? 0.25 : value > 0.2 ? 0.1 : value > 0.08 ? 0.05 : 0.02;
  return Math.max(step, Math.ceil(value / step) * step);
}

/** One line: the share of each month's postings that mention the skill. */
export function TrendChart({ points, skill }: { points: TrendPoint[]; skill: string }) {
  const [active, setActive] = useState<number | null>(null);
  const top = niceMax(Math.max(...points.map((p) => p.share_of_jobs)));
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
  const y = (share: number) => PAD.top + innerH - (share / top) * innerH;
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.share_of_jobs).toFixed(1)}`).join(" ");
  const ticks = [0, top / 2, top];
  const last = points.length - 1;
  const shown = active ?? last;

  // The pointer only has to be near a month, not on the 2px line.
  function nearest(event: React.PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * W;
    let best = 0;
    points.forEach((_, i) => {
      if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
    });
    setActive(best);
  }

  return (
    <figure className="trend">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Share of monthly postings that mention ${skill}`}
        onPointerMove={nearest}
        onPointerLeave={() => setActive(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "axis" : "grid"} x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} />
            <text className="tick" x={PAD.left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle">
              {percent(t)}
            </text>
          </g>
        ))}
        {points.map((p, i) => (
          <text key={p.posted_month} className="tick" x={x(i)} y={H - 8} textAnchor="middle">
            {points.length <= 8 || i % 2 === last % 2 ? monthLabel(p.posted_month) : ""}
          </text>
        ))}
        {active !== null && (
          <line className="crosshair" x1={x(active)} x2={x(active)} y1={PAD.top} y2={PAD.top + innerH} />
        )}
        <path className="line" d={path} />
        <circle className="marker" cx={x(shown)} cy={y(points[shown].share_of_jobs)} r={5} />
        {active === null && (
          <text className="end-label" x={x(last) + 10} y={y(points[last].share_of_jobs)} dominantBaseline="middle">
            {percent(points[last].share_of_jobs)}
          </text>
        )}
      </svg>
      <figcaption>
        {active === null ? (
          <>Hover the chart to read a month.</>
        ) : (
          <>
            <strong>{percent(points[active].share_of_jobs)}</strong> of{" "}
            {monthLabel(points[active].posted_month, true)} postings mention {skill} (
            {count(points[active].jobs)} postings)
          </>
        )}
      </figcaption>
      <table className="sr-only">
        <caption>Share of monthly postings that mention {skill}</caption>
        <thead>
          <tr>
            <th>Month</th>
            <th>Share</th>
            <th>Postings</th>
          </tr>
        </thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.posted_month}>
              <td>{monthLabel(p.posted_month, true)}</td>
              <td>{percent(p.share_of_jobs)}</td>
              <td>{p.jobs}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
