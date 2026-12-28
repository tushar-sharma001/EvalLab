from __future__ import annotations

import time
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import or_, select

from app.core import SessionLocal, utcnow
from app.evaluation import render, score_metric
from app.models import EvaluationResult, EvaluationRun, JobEvent, MetricResult, PromptVersion, TestCase
from app.provider import Generation, generate


def process_one(run_id: str | None = None, max_cases: int | None = None) -> bool:
    with SessionLocal() as db:
        eligible = or_(EvaluationRun.status == "queued",
                       (EvaluationRun.status == "running") & (EvaluationRun.lease_expires_at < utcnow()))
        query = select(EvaluationRun).where(eligible)
        if run_id is not None:
            query = query.where(EvaluationRun.id == run_id)
        run = db.scalar(query.order_by(EvaluationRun.created_at).with_for_update(skip_locked=True).limit(1))
        if run is None:
            return False
        run.status = "running"
        run.started_at = run.started_at or utcnow()
        run.lease_expires_at = utcnow() + timedelta(minutes=5)
        db.add(JobEvent(run_id=run.id, kind="running", message="Worker started"))
        db.commit()
        run_id = run.id

    with SessionLocal() as db:
        run = db.get(EvaluationRun, run_id)
        config = run.config_snapshot
        model = SimpleNamespace(**config)
        prompt = db.get(PromptVersion, config["prompt_version_id"])
        cases = db.scalars(select(TestCase).where(TestCase.dataset_version_id == config["dataset_version_id"]).order_by(TestCase.case_key)).all()
        processed = 0
        for case in cases:
            if "case_ids" in config and case.id not in config["case_ids"]:
                continue
            db.refresh(run)
            if run.cancel_requested:
                run.status, run.finished_at = "cancelled", utcnow()
                db.add(JobEvent(run_id=run.id, kind="cancelled", message="Run cancelled"))
                db.commit()
                return True
            existing = db.scalar(select(EvaluationResult).where(EvaluationResult.run_id == run.id, EvaluationResult.test_case_id == case.id))
            if existing:
                continue
            system, user_prompt = render(prompt.system_template, case), render(prompt.user_template, case)
            result = EvaluationResult(run_id=run.id, test_case_id=case.id, rendered_prompt=user_prompt, status="completed")
            try:
                if config.get("provider") == "replay":
                    actual = case.metadata_json.get("actual_output")
                    if not isinstance(actual, str) or len(actual) > 200_000:
                        raise ValueError("Replay case needs metadata.actual_output text")
                    generated = Generation(actual, None, None, None)
                else:
                    generated = generate(model, system, user_prompt)
                result.actual_output = generated.text
                result.latency_ms = generated.latency_ms
                result.input_tokens = generated.input_tokens
                result.output_tokens = generated.output_tokens
                result.token_source = "provider" if generated.input_tokens is not None else None
                db.add(result)
                db.flush()
                for metric in config["metrics"]:
                    score = score_metric(metric, generated.text, case, config.get("metric_configs", {}).get(metric))
                    db.add(MetricResult(result_id=result.id, metric_id=metric, metric_version=score.version,
                                        status=score.status, score=score.score, explanation=score.explanation,
                                        duration_ms=score.duration_ms))
                run.completed_units += 1
            except Exception as exc:
                result.status = "failed"
                result.error_message = f"{type(exc).__name__}: {str(exc)[:300]}"
                db.add(result)
                run.failed_units += 1
            run.lease_expires_at = utcnow() + timedelta(minutes=5)
            db.add(JobEvent(run_id=run.id, kind="progress", message=f"{run.completed_units + run.failed_units}/{run.total_units} cases processed"))
            db.commit()
            processed += 1
            if max_cases is not None and processed >= max_cases and run.completed_units + run.failed_units < run.total_units:
                run.status = "queued"
                run.lease_expires_at = None
                db.commit()
                return True
        run.status = "completed_with_errors" if run.failed_units else "completed"
        run.finished_at = utcnow()
        run.lease_expires_at = None
        db.add(JobEvent(run_id=run.id, kind="finished", message=run.status))
        db.commit()
        return True


def main() -> None:
    while True:
        try:
            if not process_one():
                time.sleep(2)
        except Exception:
            # A transaction failure should not silently stop all future jobs.
            import logging
            logging.exception("Worker iteration failed")
            time.sleep(2)


if __name__ == "__main__":
    main()
