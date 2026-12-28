from __future__ import annotations

import math
from collections import defaultdict
from statistics import mean

from sqlalchemy import select

from app.comparison import PASS_FAIL_METRICS
from app.models import EvaluationResult, EvaluationRun, MetricResult, TestCase


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(fraction * len(ordered)) - 1]


def project_dashboard(db, project_id: str) -> dict:
    runs = db.scalars(select(EvaluationRun).where(EvaluationRun.project_id == project_id)
                      .order_by(EvaluationRun.created_at.desc())).all()
    run_ids = [run.id for run in runs]
    results = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id.in_(run_ids))).all() if run_ids else []
    result_ids = [result.id for result in results]
    scores = db.scalars(select(MetricResult).where(MetricResult.result_id.in_(result_ids))).all() if result_ids else []
    by_result = defaultdict(list)
    for score in scores:
        by_result[score.result_id].append(score)
    by_run = {run.id: run for run in runs}
    by_model_metric = defaultdict(list)
    distributions = defaultdict(lambda: [0, 0, 0, 0, 0])
    categories = defaultdict(list)
    pass_fail = {"pass": 0, "fail": 0, "unknown": 0}
    latencies = []
    for result in results:
        run = by_run[result.run_id]
        case = db.get(TestCase, result.test_case_id)
        model_id = run.config_snapshot["model_identifier"]
        dataset_version_id = run.config_snapshot["dataset_version_id"]
        parameter_label = f"T={run.config_snapshot['temperature']}, max={run.config_snapshot['max_tokens']}"
        metrics = by_result[result.id]
        pass_scores = [score.score for score in metrics if score.metric_id in PASS_FAIL_METRICS and score.status == "scored"]
        if result.status != "completed":
            pass_fail["fail"] += 1
        elif pass_scores:
            pass_fail["pass" if all(value == 1.0 for value in pass_scores) else "fail"] += 1
        else:
            pass_fail["unknown"] += 1
        if result.latency_ms is not None:
            latencies.append(result.latency_ms)
        for score in metrics:
            if score.status != "scored" or score.score is None:
                continue
            by_model_metric[(model_id, parameter_label, dataset_version_id, score.metric_id, score.metric_version)].append(score.score)
            distributions[f"{score.metric_id}@{score.metric_version}"][min(4, int(score.score * 4))] += 1
            if score.metric_id == "exact_match":
                categories[str(case.metadata_json.get("difficulty", "unlabelled"))].append(score.score)
    model_comparison = [
        {"model": model, "parameters": parameters, "dataset_version_id": dataset_version_id,
         "metric_id": metric, "metric_version": version, "mean": mean(values), "count": len(values)}
        for (model, parameters, dataset_version_id, metric, version), values in sorted(by_model_metric.items())
    ]
    category_performance = [
        {"category": category, "mean_exact_match": mean(values), "count": len(values)}
        for category, values in sorted(categories.items())
    ]
    run_performance = []
    for run in reversed(runs):
        run_scores = [score.score for result in results if result.run_id == run.id
                      for score in by_result[result.id]
                      if score.metric_id == "exact_match" and score.status == "scored" and score.score is not None]
        if run_scores:
            run_performance.append({"run_id": run.id, "created_at": run.created_at,
                                    "mean_exact_match": mean(run_scores), "count": len(run_scores),
                                    "dataset_version_id": run.config_snapshot["dataset_version_id"]})
    return {
        "total_runs": len(runs),
        "evaluated_cases": sum(run.completed_units for run in runs),
        "failed_cases": sum(run.failed_units for run in runs),
        "recent_runs": [{"id": run.id, "status": run.status, "created_at": run.created_at,
                         "total_units": run.total_units, "completed_units": run.completed_units,
                         "failed_units": run.failed_units} for run in runs[:10]],
        "model_comparison": model_comparison,
        "score_distributions": dict(distributions),
        "latency_percentiles_ms": {"p50": percentile(latencies, 0.5), "p95": percentile(latencies, 0.95),
                                   "p99": percentile(latencies, 0.99), "count": len(latencies)},
        "pass_fail": pass_fail,
        "category_performance": category_performance,
        "run_performance": run_performance,
    }
