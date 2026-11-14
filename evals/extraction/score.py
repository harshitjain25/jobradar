"""Score the model's extraction against your hand labels:  python -m evals.extraction.score

- single-value fields: accuracy (exact match; numbers within 1%)
- required_skills: precision / recall / F1 over the skill sets (case-insensitive, aliases merged)
Fields still marked "?" are skipped, so you can score while labeling.
Also prints the measured LLM cost per 1k jobs from core.llm_calls.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import psycopg

from enrichment.schema import normalize_skills
from ingestion.collector.config import load_settings

from .sample import LABEL_FIELDS, OUT


def _same(a, b) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(float(a) - float(b)) <= 0.01 * max(abs(float(a)), abs(float(b)), 1.0)
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return a == b


def score(labels: list[dict], predictions: dict[str, dict]) -> dict:
    exact = defaultdict(lambda: [0, 0])  # field -> [correct, total]
    misses = defaultdict(list)
    tp = fp = fn = 0
    for item in labels:
        pred = predictions.get(item["job_key"])
        if pred is None:
            continue
        for field in LABEL_FIELDS:
            truth = item["label"].get(field, "?")
            if truth == "?":
                continue
            if field == "required_skills":
                t = {s.lower() for s in normalize_skills(truth)}
                p = {s.lower() for s in normalize_skills(pred[field] or [])}
                tp, fp, fn = tp + len(t & p), fp + len(p - t), fn + len(t - p)
                continue
            ok = _same(truth, pred[field])
            exact[field][0] += ok
            exact[field][1] += 1
            if not ok:
                misses[field].append((item["job_key"], truth, pred[field]))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {
        "accuracy": {f: (c / n, n) for f, (c, n) in exact.items()},
        "skills": {"precision": precision, "recall": recall, "f1": f1},
        "misses": misses,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show-misses", action="store_true")
    args = parser.parse_args(argv)

    labels = [json.loads(line) for line in Path(OUT).read_text().splitlines() if line.strip()]
    keys = [item["job_key"] for item in labels]
    with psycopg.connect(load_settings().postgres_dsn) as conn:
        cols = ", ".join(LABEL_FIELDS)
        rows = conn.execute(
            f"SELECT job_key, {cols} FROM core.jobs WHERE job_key = ANY(%s)", (keys,)
        ).fetchall()
        cost = conn.execute(
            """SELECT count(*) FILTER (WHERE status = 'ok'), sum(cost_usd),
                      avg(input_tokens), avg(output_tokens), avg(latency_ms),
                      count(*) FILTER (WHERE status <> 'ok')
               FROM core.llm_calls"""
        ).fetchone()
    predictions = {r[0]: dict(zip(LABEL_FIELDS, r[1:], strict=True)) for r in rows}

    result = score(labels, predictions)
    print(f"Extraction eval: {len(labels)} labeled jobs\n")
    print(f"{'field':<20}{'accuracy':>10}{'n':>6}")
    for field, (acc, n) in sorted(result["accuracy"].items()):
        print(f"{field:<20}{acc:>10.1%}{n:>6}")
    s = result["skills"]
    if s["precision"] is not None:
        print(
            f"\nrequired_skills  precision {s['precision']:.1%}  recall {s['recall']:.1%}"
            f"  F1 {s['f1']:.1%}"
        )
    ok, total, avg_in, avg_out, avg_ms, failed = cost
    if ok:
        print(
            f"\nLLM cost: ${float(total):.4f} for {ok} jobs"
            f" = ${float(total) / ok * 1000:.2f} per 1k"
            f" | avg {avg_in:.0f} in / {avg_out:.0f} out tokens, {avg_ms / 1000:.1f}s"
            f" | {failed} failed calls"
        )
    if args.show_misses:
        for field, items in result["misses"].items():
            print(f"\n{field}:")
            for key, truth, pred in items:
                print(f"  {key}: label={truth!r} model={pred!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
