"""Score the ranking against your labels:  python -m evals.matching.score

precision@k = of the k highest-ranked jobs you labeled, the share you marked "good".
The baseline is the share of "good" among the randomly picked lower-ranked jobs: if the
ranking works, precision@10 should be clearly higher than the baseline.
"""

import json
from pathlib import Path

HERE = Path(__file__).parent
TOP = 25


def precision_at(labels_in_rank_order: list[str], k: int) -> float | None:
    top = labels_in_rank_order[:k]
    return sum(label == "good" for label in top) / len(top) if top else None


def score(labels: dict[str, str], ranking: dict[str, dict]) -> dict:
    """labels: job_key -> good | bad | ?   ranking: job_key -> {rank, score}"""
    done = {k: v for k, v in labels.items() if v in ("good", "bad") and k in ranking}
    by_rank = sorted(done, key=lambda k: ranking[k]["rank"])
    top = [done[k] for k in by_rank if ranking[k]["rank"] <= TOP]
    rest = [done[k] for k in by_rank if ranking[k]["rank"] > TOP]
    return {
        "labeled": len(done),
        "unlabeled": len(labels) - len(done),
        "precision_at_10": precision_at(top, 10),
        "precision_at_25": precision_at(top, 25),
        "baseline_lower_ranked": precision_at(rest, len(rest)),
    }


def main() -> int:
    labels = {}
    for line in (HERE / "labels.jsonl").read_text().splitlines():
        row = json.loads(line)
        labels[row["job_key"]] = str(row["fit"]).strip().lower()
    result = score(labels, json.loads((HERE / "ranking.json").read_text()))
    print(f"labeled {result['labeled']}, still '?' {result['unlabeled']}")
    for name in ("precision_at_10", "precision_at_25", "baseline_lower_ranked"):
        value = result[name]
        print(f"{name:24} {'n/a' if value is None else f'{value:.0%}'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
