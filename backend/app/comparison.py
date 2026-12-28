from __future__ import annotations

import math
from statistics import mean

from sqlalchemy import select

from app.models import EvaluationResult, EvaluationRun, MetricResult, TestCase

PASS_FAIL_METRICS = {"exact_match", "normalized_exact_match", "json_validity", "json_schema"}


def _rows(db, run_id: str):
    results = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id)).all()
    collected = {}
    for result in results:
        case = db.get(TestCase, result.test_case_id)
        metrics = db.scalars(select(MetricResult).where(MetricResult.result_id == result.id)).all()
        collected[case.case_key] = {
            "case_key": case.case_key, "status": result.status,
            "latency_ms": result.latency_ms,
            "scores": {m.metric_id: {"version": m.metric_version, "status": m.status, "score": m.score} for m in metrics},
        }
    return collected


def _mean_score(rows: dict, metric_id: str, version: str | None):
    values = [
        row["scores"][metric_id]["score"] for row in rows.values()
        if metric_id in row["scores"] and row["scores"][metric_id]["status"] == "scored"
        and row["scores"][metric_id]["version"] == version
    ]
    return {"mean": mean(values) if values else None, "count": len(values)}


def _p95(rows: dict):
    values = sorted(row["latency_ms"] for row in rows.values() if row["latency_ms"] is not None)
    return values[math.ceil(0.95 * len(values)) - 1] if values else None


def _passed(row: dict) -> bool:
    if row["status"] != "completed":
        return False
    relevant = [score for metric, score in row["scores"].items() if metric in PASS_FAIL_METRICS and score["status"] == "scored"]
    return bool(relevant) and all(score["score"] == 1.0 for score in relevant)


def compare(db, baseline: EvaluationRun, candidate: EvaluationRun, rules: list[dict] | None = None) -> dict:
    warnings = []
    comparable = baseline.config_snapshot["dataset_version_id"] == candidate.config_snapshot["dataset_version_id"]
    if not comparable:
        warnings.append("Dataset versions differ; per-case pairing is unavailable.")
    baseline_metrics = set(baseline.config_snapshot["metrics"])
    candidate_metrics = set(candidate.config_snapshot["metrics"])
    common = sorted(baseline_metrics & candidate_metrics)
    if baseline_metrics != candidate_metrics:
        warnings.append("Metric selections differ; only shared metrics are compared.")
    before, after = _rows(db, baseline.id), _rows(db, candidate.id)
    metric_changes = {}
    for metric in common:
        versions_before = {s["version"] for row in before.values() if (s := row["scores"].get(metric))}
        versions_after = {s["version"] for row in after.values() if (s := row["scores"].get(metric))}
        version = next(iter(versions_before)) if len(versions_before) == 1 and versions_before == versions_after else None
        if version is None and versions_before and versions_after:
            warnings.append(f"{metric} versions differ; score change is unavailable.")
        old = _mean_score(before, metric, version) if version else {"mean": None, "count": 0}
        new = _mean_score(after, metric, version) if version else {"mean": None, "count": 0}
        delta = new["mean"] - old["mean"] if new["mean"] is not None and old["mean"] is not None else None
        metric_changes[metric] = {"version": version, "baseline": old, "candidate": new, "delta": delta}
    paired = sorted(set(before) & set(after)) if comparable else []
    has_pass_fail = bool(baseline_metrics & candidate_metrics & PASS_FAIL_METRICS)
    if not has_pass_fail:
        warnings.append("No shared pass/fail metric is available for new-failure classification.")
    newly_failing = [key for key in paired if _passed(before[key]) and not _passed(after[key])]
    recovered = [key for key in paired if not _passed(before[key]) and _passed(after[key])]
    baseline_p95, candidate_p95 = _p95(before), _p95(after)
    checks = []
    for rule in rules or []:
        kind = rule.get("kind")
        value = rule.get("value")
        metric = rule.get("metric_id")
        observed = None
        if kind == "min_mean" and metric in metric_changes:
            observed = metric_changes[metric]["candidate"]["mean"]
            passed = observed is not None and observed >= value
        elif kind == "max_drop" and metric in metric_changes:
            observed = metric_changes[metric]["delta"]
            passed = observed is not None and observed >= -value
        elif kind == "max_p95_latency_ms":
            observed = candidate_p95
            passed = observed is not None and observed <= value
        elif kind == "no_new_failures":
            observed = len(newly_failing) if comparable and paired and has_pass_fail else None
            passed = observed == 0
        else:
            passed = False
        checks.append({"kind": kind, "metric_id": metric, "limit": value, "observed": observed,
                       "status": "unavailable" if observed is None else ("pass" if passed else "fail")})
    outcome = "fail" if any(x["status"] == "fail" for x in checks) else "inconclusive" if any(x["status"] == "unavailable" for x in checks) else "pass"
    return {
        "baseline_run_id": baseline.id, "candidate_run_id": candidate.id,
        "warnings": warnings, "paired_count": len(paired),
        "newly_failing": newly_failing, "recovered": recovered,
        "metric_changes": metric_changes,
        "latency_p95_ms": {"baseline": baseline_p95, "candidate": candidate_p95},
        "latency_sample_count": {"baseline": sum(x["latency_ms"] is not None for x in before.values()),
                                 "candidate": sum(x["latency_ms"] is not None for x in after.values())},
        "checks": checks, "outcome": outcome,
    }
