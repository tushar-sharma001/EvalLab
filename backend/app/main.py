from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import platform
import re
import secrets
from datetime import timedelta
from typing import Literal
from uuid import uuid4

from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from jsonschema import SchemaError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analytics import project_dashboard
from app.auth import create_login, current_session, current_user, digest, hasher, require_project, set_login_cookie, check_auth_rate, record_auth_failure, clear_auth_failures
from app.core import FRONTEND_ORIGIN, MAX_CASES, MAX_IMPORT_BYTES, db_session, utcnow
from app.evaluation import METRICS, parse_cases, render, safe_csv_cell, validate_schema, validate_template
from app.models import (
    ApiKey, Dataset, DatasetVersion, EvaluationResult, EvaluationRun, Experiment, HumanReview, JobEvent,
    LoginSession, MetricResult, ModelConfig, Project, ProjectMember, Prompt, RegressionReport,
    PromptVersion, TestCase, User,
)
from app.provider import test_connection, validate_ollama_endpoint
from app.comparison import compare

app = FastAPI(title="EvalLab API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[FRONTEND_ORIGIN], allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key"])



@app.middleware("http")
async def request_identifier(request: Request, call_next):
    request_id = str(uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": "http_error", "message": str(exc.detail),
                           "request_id": request.state.request_id}},
        headers={"X-Request-ID": request.state.request_id},
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(part) for part in item["loc"]),
                "message": item["msg"]} for item in exc.errors()]
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "validation_error", "message": "Invalid request",
                           "details": details, "request_id": request.state.request_id}},
        headers={"X-Request-ID": request.state.request_id},
    )

class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    display_name: str | None = Field(default=None, max_length=120)


class Named(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ModelInput(Named):
    provider: Literal["ollama", "replay"] = "ollama"
    endpoint: str = "http://localhost:11434"
    model_identifier: str = Field(min_length=1, max_length=120)
    temperature: float = Field(default=0, ge=0, le=2)
    max_tokens: int = Field(default=256, ge=1, le=8192)
    timeout_seconds: int = Field(default=60, ge=1, le=600)


class PromptInput(Named):
    system_template: str = ""
    user_template: str = "{{user_input}}"
    change_notes: str = ""


class PromptVersionInput(BaseModel):
    system_template: str = ""
    user_template: str = "{{user_input}}"
    change_notes: str = ""


class ExperimentInput(Named):
    dataset_version_id: str
    prompt_version_id: str
    model_id: str
    metrics: list[str] = Field(min_length=1)
    metric_configs: dict[str, dict] = Field(default_factory=dict)


def project_data(project: Project) -> dict:
    return {"id": project.id, "name": project.name, "slug": project.slug, "created_at": project.created_at}


def model_data(model: ModelConfig) -> dict:
    return {"id": model.id, "name": model.name, "provider": model.provider, "endpoint": model.endpoint,
            "model_identifier": model.model_identifier, "temperature": model.temperature,
            "max_tokens": model.max_tokens, "timeout_seconds": model.timeout_seconds}


def run_data(run: EvaluationRun) -> dict:
    return {"id": run.id, "experiment_id": run.experiment_id, "status": run.status,
            "total_units": run.total_units, "completed_units": run.completed_units,
            "failed_units": run.failed_units, "created_at": run.created_at, "finished_at": run.finished_at}


def scoped(db: Session, project_id: str, user: User, write: bool = False) -> Project:
    require_project(db, project_id, user, write)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def owned(db: Session, cls, item_id: str, project_id: str, user: User, write: bool = False):
    scoped(db, project_id, user, write)
    item = db.get(cls, item_id)
    if item is None or item.project_id != project_id:
        raise HTTPException(404, "Resource not found")
    return item


def commit_or_conflict(db: Session):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Name or key already exists") from exc


def flush_or_conflict(db: Session):
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Name or key already exists") from exc


@app.get("/api/v1/health/live")
def live():
    return {"status": "ok"}


@app.get("/api/v1/health/ready")
def ready(db: Session = Depends(db_session)):
    try:
        version = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if not version:
            raise RuntimeError("Database schema is missing")
    except Exception as exc:
        raise HTTPException(503, "Database is not ready") from exc
    return {"status": "ok", "schema_version": version}


@app.post("/api/v1/auth/register", status_code=201)
def register(data: Credentials, response: Response, request: Request, db: Session = Depends(db_session)):
    email = data.email.strip().casefold()
    rate_key = check_auth_rate(db, "register", "", request.client.host if request.client else "")
    record_auth_failure(db, rate_key)
    if "@" not in email:
        raise HTTPException(422, "Enter a valid email")
    user = User(email=email, password_hash=hasher.hash(data.password), display_name=data.display_name or email.split("@")[0])
    db.add(user)
    commit_or_conflict(db)
    token, csrf = create_login(db, user)
    set_login_cookie(response, token)
    return {"user": {"id": user.id, "email": user.email, "display_name": user.display_name}, "csrf_token": csrf}


@app.post("/api/v1/auth/login")
def login(data: Credentials, response: Response, request: Request, db: Session = Depends(db_session)):
    email = data.email.strip().casefold()
    rate_key = check_auth_rate(db, "login", email, request.client.host if request.client else "")
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        record_auth_failure(db, rate_key)
        raise HTTPException(401, "Invalid credentials")
    try:
        hasher.verify(user.password_hash, data.password)
    except VerifyMismatchError as exc:
        record_auth_failure(db, rate_key)
        raise HTTPException(401, "Invalid credentials") from exc
    clear_auth_failures(db, rate_key)
    token, csrf = create_login(db, user)
    set_login_cookie(response, token)
    return {"user": {"id": user.id, "email": user.email, "display_name": user.display_name}, "csrf_token": csrf}


@app.get("/api/v1/auth/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "display_name": user.display_name}


@app.get("/api/v1/auth/csrf")
def csrf(identity: tuple[User, LoginSession] = Depends(current_session), db: Session = Depends(db_session)):
    token = secrets.token_urlsafe(32)
    identity[1].csrf_hash = digest(token)
    db.commit()
    return {"csrf_token": token}


@app.post("/api/v1/auth/logout")
def logout(response: Response, identity: tuple[User, LoginSession] = Depends(current_session), db: Session = Depends(db_session)):
    identity[1].revoked_at = utcnow()
    db.commit()
    response.delete_cookie("evallab_session", path="/")
    return {"ok": True}


@app.get("/api/v1/projects")
def list_projects(user: User = Depends(current_user), db: Session = Depends(db_session)):
    projects = db.scalars(select(Project).join(ProjectMember).where(ProjectMember.user_id == user.id).order_by(Project.created_at.desc())).all()
    return {"items": [project_data(x) for x in projects]}


@app.post("/api/v1/projects", status_code=201)
def create_project(data: Named, user: User = Depends(current_user), db: Session = Depends(db_session)):
    slug = re.sub(r"[^a-z0-9]+", "-", data.name.casefold()).strip("-")
    if not slug:
        raise HTTPException(422, "Project name needs letters or numbers")
    project = Project(name=data.name, slug=slug, owner_user_id=user.id)
    db.add(project)
    flush_or_conflict(db)
    db.add(ProjectMember(project_id=project.id, user_id=user.id, role="owner"))
    commit_or_conflict(db)
    return project_data(project)


@app.get("/api/v1/projects/{project_id}")
def get_project(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    return project_data(scoped(db, project_id, user))


@app.get("/api/v1/model-providers")
def providers(user: User = Depends(current_user)):
    return {"items": [{"id": "ollama", "name": "Ollama", "local": True},
                      {"id": "replay", "name": "Dataset outputs", "local": True}]}


@app.get("/api/v1/projects/{project_id}/models")
def list_models(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    return {"items": [model_data(x) for x in db.scalars(select(ModelConfig).where(ModelConfig.project_id == project_id)).all()]}


@app.post("/api/v1/projects/{project_id}/models", status_code=201)
def add_model(project_id: str, data: ModelInput, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user, True)
    try:
        endpoint = validate_ollama_endpoint(data.endpoint) if data.provider == "ollama" else "replay://dataset"
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    model = ModelConfig(project_id=project_id, endpoint=endpoint, **data.model_dump(exclude={"endpoint"}))
    db.add(model)
    commit_or_conflict(db)
    return model_data(model)


@app.post("/api/v1/projects/{project_id}/models/{model_id}/connection-test")
def check_model(project_id: str, model_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    model = owned(db, ModelConfig, model_id, project_id, user, True)
    try:
        return test_connection(model)
    except Exception as exc:
        raise HTTPException(503, f"Connection test failed: {type(exc).__name__}") from exc


@app.get("/api/v1/projects/{project_id}/datasets")
def list_datasets(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    items = db.scalars(select(Dataset).where(Dataset.project_id == project_id)).all()
    return {"items": [{"id": x.id, "name": x.name, "current_version_id": x.current_version_id} for x in items]}


@app.post("/api/v1/projects/{project_id}/datasets", status_code=201)
def add_dataset(project_id: str, data: Named, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user, True)
    dataset = Dataset(project_id=project_id, name=data.name)
    db.add(dataset)
    commit_or_conflict(db)
    return {"id": dataset.id, "name": dataset.name}


@app.post("/api/v1/projects/{project_id}/datasets/{dataset_id}/imports", status_code=201)
async def import_dataset(project_id: str, dataset_id: str, file: UploadFile = File(...),
                         user: User = Depends(current_user), db: Session = Depends(db_session)):
    dataset = owned(db, Dataset, dataset_id, project_id, user, True)
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "Dataset exceeds 2 MB")
    try:
        cases, content_hash = parse_cases(raw, file.filename or "")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if len(cases) > MAX_CASES:
        raise HTTPException(413, "Dataset exceeds 2,000 cases")
    latest = db.scalar(select(func.max(DatasetVersion.version_number)).where(DatasetVersion.dataset_id == dataset.id)) or 0
    version = DatasetVersion(dataset_id=dataset.id, version_number=latest + 1, content_sha256=content_hash, case_count=len(cases))
    db.add(version)
    flush_or_conflict(db)
    db.add_all(TestCase(dataset_version_id=version.id, **case) for case in cases)
    dataset.current_version_id = version.id
    db.commit()
    return {"id": version.id, "version_number": version.version_number, "case_count": version.case_count, "content_sha256": content_hash}


@app.get("/api/v1/projects/{project_id}/datasets/{dataset_id}/versions")
def list_dataset_versions(project_id: str, dataset_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    dataset = owned(db, Dataset, dataset_id, project_id, user)
    versions = db.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id).order_by(DatasetVersion.version_number.desc())).all()
    return {"items": [{"id": x.id, "version_number": x.version_number, "case_count": x.case_count, "content_sha256": x.content_sha256} for x in versions]}


@app.get("/api/v1/projects/{project_id}/dataset-versions/{version_id}/cases")
def list_cases(project_id: str, version_id: str, limit: int = 25, offset: int = 0,
               user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    version = db.get(DatasetVersion, version_id)
    dataset = db.get(Dataset, version.dataset_id) if version else None
    if dataset is None or dataset.project_id != project_id:
        raise HTTPException(404, "Dataset version not found")
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(422, "Invalid pagination")
    cases = db.scalars(select(TestCase).where(TestCase.dataset_version_id == version_id).order_by(TestCase.case_key).limit(limit).offset(offset)).all()
    return {"items": [{"id": x.id, "case_key": x.case_key, "user_input": x.user_input,
                       "expected_output": x.expected_output, "reference_answer": x.reference_answer,
                       "retrieved_context": x.retrieved_context, "relevant_document_ids": x.relevant_document_ids} for x in cases],
            "total": version.case_count}


@app.get("/api/v1/projects/{project_id}/prompts")
def list_prompts(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    items = db.scalars(select(Prompt).where(Prompt.project_id == project_id)).all()
    return {"items": [{"id": x.id, "name": x.name, "current_version_id": x.current_version_id} for x in items]}


@app.post("/api/v1/projects/{project_id}/prompts", status_code=201)
def add_prompt(project_id: str, data: PromptInput, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user, True)
    try:
        validate_template(data.system_template)
        validate_template(data.user_template)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    prompt = Prompt(project_id=project_id, name=data.name)
    db.add(prompt)
    flush_or_conflict(db)
    version = PromptVersion(prompt_id=prompt.id, version_number=1, **data.model_dump(exclude={"name"}))
    db.add(version)
    flush_or_conflict(db)
    prompt.current_version_id = version.id
    db.commit()
    return {"id": prompt.id, "name": prompt.name, "current_version_id": version.id}


@app.post("/api/v1/projects/{project_id}/prompts/{prompt_id}/versions", status_code=201)
def add_prompt_version(project_id: str, prompt_id: str, data: PromptVersionInput,
                       user: User = Depends(current_user), db: Session = Depends(db_session)):
    prompt = owned(db, Prompt, prompt_id, project_id, user, True)
    try:
        validate_template(data.system_template)
        validate_template(data.user_template)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    latest = db.scalar(select(func.max(PromptVersion.version_number)).where(PromptVersion.prompt_id == prompt.id)) or 0
    version = PromptVersion(prompt_id=prompt.id, version_number=latest + 1, **data.model_dump())
    db.add(version)
    flush_or_conflict(db)
    prompt.current_version_id = version.id
    db.commit()
    return {"id": version.id, "version_number": version.version_number}


@app.get("/api/v1/projects/{project_id}/prompts/{prompt_id}/versions")
def list_prompt_versions(project_id: str, prompt_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    prompt = owned(db, Prompt, prompt_id, project_id, user)
    versions = db.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt.id).order_by(PromptVersion.version_number.desc())).all()
    return {"items": [{"id": x.id, "version_number": x.version_number, "system_template": x.system_template,
                       "user_template": x.user_template, "change_notes": x.change_notes} for x in versions]}


@app.get("/api/v1/metrics")
def metrics(user: User = Depends(current_user)):
    return {"items": [{"id": key, "version": "1.0.0", **value} for key, value in METRICS.items()]}


@app.get("/api/v1/projects/{project_id}/experiments")
def list_experiments(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    items = db.scalars(select(Experiment).where(Experiment.project_id == project_id).order_by(Experiment.created_at.desc())).all()
    return {"items": [{"id": x.id, "name": x.name, "dataset_version_id": x.dataset_version_id,
                       "prompt_version_id": x.prompt_version_id, "model_id": x.model_id, "metrics": x.metrics, "metric_configs": x.metric_configs} for x in items]}


@app.post("/api/v1/projects/{project_id}/experiments", status_code=201)
def add_experiment(project_id: str, data: ExperimentInput, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user, True)
    version = db.get(DatasetVersion, data.dataset_version_id)
    dataset = db.get(Dataset, version.dataset_id) if version else None
    prompt_version = db.get(PromptVersion, data.prompt_version_id)
    prompt = db.get(Prompt, prompt_version.prompt_id) if prompt_version else None
    model = db.get(ModelConfig, data.model_id)
    if dataset is None or dataset.project_id != project_id or prompt is None or prompt.project_id != project_id or model is None or model.project_id != project_id:
        raise HTTPException(422, "Dataset version, prompt version and model must belong to this project")
    if len(set(data.metrics)) != len(data.metrics) or any(x not in METRICS for x in data.metrics):
        raise HTTPException(422, "Unknown or duplicate metric")
    if set(data.metric_configs) - set(data.metrics):
        raise HTTPException(422, "Metric configuration must match selected metrics")
    if "json_schema" in data.metrics:
        schema = data.metric_configs.get("json_schema", {}).get("schema")
        if schema is None:
            raise HTTPException(422, "json_schema requires a schema")
        try:
            validate_schema(schema)
        except (SchemaError, ValueError) as exc:
            raise HTTPException(422, f"Invalid JSON Schema: {exc}") from exc
    item = Experiment(project_id=project_id, **data.model_dump())
    db.add(item)
    db.commit()
    return {"id": item.id, **data.model_dump()}


@app.post("/api/v1/projects/{project_id}/experiments/{experiment_id}/runs", status_code=202)
def start_run(project_id: str, experiment_id: str, idempotency_key: str = Header(..., alias="Idempotency-Key"),
              user: User = Depends(current_user), db: Session = Depends(db_session)):
    experiment = owned(db, Experiment, experiment_id, project_id, user, True)
    if not 1 <= len(idempotency_key) <= 120:
        raise HTTPException(422, "Invalid idempotency key")
    existing = db.scalar(select(EvaluationRun).where(EvaluationRun.project_id == project_id, EvaluationRun.idempotency_key == idempotency_key))
    if existing:
        if existing.experiment_id != experiment_id:
            raise HTTPException(409, "Idempotency key used for another experiment")
        return run_data(existing)
    version = db.get(DatasetVersion, experiment.dataset_version_id)
    model = db.get(ModelConfig, experiment.model_id)
    prompt = db.get(PromptVersion, experiment.prompt_version_id)
    prompt_hash = hashlib.sha256((prompt.system_template + "\0" + prompt.user_template).encode()).hexdigest()
    snapshot = {"dataset_version_id": version.id, "dataset_sha256": version.content_sha256,
                "prompt_version_id": prompt.id, "prompt_sha256": prompt_hash,
                "app_version": app.version, "python_version": platform.python_version(),
                "model_id": model.id, "provider": model.provider, "model_identifier": model.model_identifier,
                "endpoint": model.endpoint, "temperature": model.temperature, "max_tokens": model.max_tokens,
                "timeout_seconds": model.timeout_seconds, "metrics": experiment.metrics,
                "metric_configs": experiment.metric_configs}
    run = EvaluationRun(project_id=project_id, experiment_id=experiment.id, config_snapshot=snapshot,
                        idempotency_key=idempotency_key, total_units=version.case_count)
    db.add(run)
    flush_or_conflict(db)
    db.add(JobEvent(run_id=run.id, kind="queued", message="Run queued"))
    commit_or_conflict(db)
    return run_data(run)


@app.get("/api/v1/projects/{project_id}/runs")
def list_runs(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    items = db.scalars(select(EvaluationRun).where(EvaluationRun.project_id == project_id).order_by(EvaluationRun.created_at.desc()).limit(100)).all()
    return {"items": [run_data(x) for x in items]}


@app.get("/api/v1/projects/{project_id}/runs/{run_id}")
def get_run(project_id: str, run_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    run = owned(db, EvaluationRun, run_id, project_id, user)
    return {**run_data(run), "config_snapshot": run.config_snapshot}


@app.post("/api/v1/projects/{project_id}/runs/{run_id}/advance")
def advance_run(project_id: str, run_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    run = owned(db, EvaluationRun, run_id, project_id, user, True)
    if run.status in ("completed", "completed_with_errors", "cancelled"):
        return run_data(run)
    from app.worker import process_one
    process_one(run_id=run_id, max_cases=1)
    db.expire_all()
    return run_data(db.get(EvaluationRun, run_id))


@app.get("/api/v1/projects/{project_id}/runs/{run_id}/events")
def events(project_id: str, run_id: str, after: int = 0, user: User = Depends(current_user), db: Session = Depends(db_session)):
    owned(db, EvaluationRun, run_id, project_id, user)
    items = db.scalars(select(JobEvent).where(JobEvent.run_id == run_id, JobEvent.id > after).order_by(JobEvent.id).limit(100)).all()
    return {"items": [{"id": x.id, "kind": x.kind, "message": x.message, "created_at": x.created_at} for x in items]}


@app.post("/api/v1/projects/{project_id}/runs/{run_id}/cancel")
def cancel_run(project_id: str, run_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    run = owned(db, EvaluationRun, run_id, project_id, user, True)
    if run.status not in ("queued", "running"):
        raise HTTPException(409, "Run is already finished")
    run.cancel_requested = True
    if run.status == "queued":
        run.status, run.finished_at = "cancelled", utcnow()
    db.commit()
    return run_data(run)


@app.get("/api/v1/projects/{project_id}/runs/{run_id}/results")
def list_results(project_id: str, run_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    owned(db, EvaluationRun, run_id, project_id, user)
    items = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.created_at)).all()
    return {"items": [result_data(db, x) for x in items]}


def result_data(db: Session, item: EvaluationResult):
    case = db.get(TestCase, item.test_case_id)
    scores = db.scalars(select(MetricResult).where(MetricResult.result_id == item.id)).all()
    reviews = db.scalars(select(HumanReview).where(HumanReview.result_id == item.id)).all()
    run = db.get(EvaluationRun, item.run_id)
    prompt = db.get(PromptVersion, run.config_snapshot["prompt_version_id"])
    return {"id": item.id, "case_key": case.case_key, "user_input": case.user_input,
            "expected_output": case.expected_output, "reference_answer": case.reference_answer,
            "retrieved_context": case.retrieved_context, "relevant_document_ids": case.relevant_document_ids,
            "system_prompt": render(prompt.system_template, case),
            "model_config": {key: run.config_snapshot.get(key) for key in ("model_identifier", "endpoint", "temperature", "max_tokens", "timeout_seconds")},
            "actual_output": item.actual_output,
            "rendered_prompt": item.rendered_prompt, "status": item.status,
            "error_message": item.error_message, "latency_ms": item.latency_ms,
            "input_tokens": item.input_tokens, "output_tokens": item.output_tokens,
            "token_source": item.token_source,
            "metrics": [{"id": x.metric_id, "version": x.metric_version, "status": x.status,
                         "score": x.score, "explanation": x.explanation, "duration_ms": x.duration_ms} for x in scores],
            "human_reviews": [{"verdict": x.verdict, "notes": x.notes, "updated_at": x.updated_at} for x in reviews]}


@app.get("/api/v1/projects/{project_id}/results/{result_id}")
def get_result(project_id: str, result_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    item = db.get(EvaluationResult, result_id)
    run = db.get(EvaluationRun, item.run_id) if item else None
    if run is None or run.project_id != project_id:
        raise HTTPException(404, "Result not found")
    return result_data(db, item)


@app.get("/api/v1/projects/{project_id}/runs/{run_id}/export")
def export_run(project_id: str, run_id: str, format: str = "json",
               user: User = Depends(current_user), db: Session = Depends(db_session)):
    run = owned(db, EvaluationRun, run_id, project_id, user)
    results = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id)).all()
    manifest = {"run": {**run_data(run), "config_snapshot": run.config_snapshot},
                "limitations": ["Token usage comes from the provider when supplied.",
                                "Lexical similarity does not verify factual correctness."]}
    rows = [result_data(db, item) for item in results]
    if format == "json":
        return {**manifest, "results": rows}
    if format == "jsonl":
        lines = [json.dumps({"manifest": jsonable_encoder(manifest)})]
        lines.extend(json.dumps({"result": jsonable_encoder(row)}) for row in rows)
        return Response("\n".join(lines) + "\n", media_type="application/x-ndjson")
    if format == "csv":
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["case_key", "status", "actual_output", "expected_output", "latency_ms", "metrics"])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: safe_csv_cell(json.dumps(row[key]) if key == "metrics" else row.get(key)) for key in writer.fieldnames})
        return Response(output.getvalue(), media_type="text/csv")
    if format == "html":
        parts = ["<!doctype html><html><head><meta charset='utf-8'><title>EvalLab report</title><style>body{font:14px system-ui;max-width:960px;margin:40px auto;color:#1d2329}pre{white-space:pre-wrap;border:1px solid #ddd;padding:12px}article{border-top:1px solid #ddd;margin-top:20px}</style></head><body><h1>EvalLab run report</h1>"]
        parts.append("<h2>Manifest</h2><pre>" + html.escape(json.dumps(jsonable_encoder(manifest), indent=2)) + "</pre>")
        for row in rows:
            parts.append("<article><h2>Case " + html.escape(row["case_key"]) + "</h2><pre>" + html.escape(json.dumps(jsonable_encoder(row), indent=2)) + "</pre></article>")
        parts.append("</body></html>")
        return Response("".join(parts), media_type="text/html")
    raise HTTPException(422, "Format must be json, jsonl, csv or html")


@app.get("/api/v1/projects/{project_id}/dashboard")
def dashboard(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    return project_dashboard(db, project_id)


class ComparisonInput(BaseModel):
    baseline_run_id: str
    candidate_run_id: str
    rules: list[dict] = Field(default_factory=list)


def comparison_runs(db: Session, project_id: str, user: User, data: ComparisonInput):
    baseline = owned(db, EvaluationRun, data.baseline_run_id, project_id, user)
    candidate = owned(db, EvaluationRun, data.candidate_run_id, project_id, user)
    if baseline.status not in ("completed", "completed_with_errors") or candidate.status not in ("completed", "completed_with_errors"):
        raise HTTPException(409, "Both runs must be finished")
    for rule in data.rules:
        if rule.get("kind") not in ("min_mean", "max_drop", "max_p95_latency_ms", "no_new_failures"):
            raise HTTPException(422, "Unsupported regression rule")
        if rule["kind"] != "no_new_failures" and (not isinstance(rule.get("value"), (int, float)) or rule["value"] < 0):
            raise HTTPException(422, "Rule value must be nonnegative")
    return baseline, candidate


@app.post("/api/v1/projects/{project_id}/comparisons")
def compare_runs(project_id: str, data: ComparisonInput, user: User = Depends(current_user), db: Session = Depends(db_session)):
    baseline, candidate = comparison_runs(db, project_id, user, data)
    return compare(db, baseline, candidate, data.rules)


@app.post("/api/v1/projects/{project_id}/regressions", status_code=201)
def save_regression(project_id: str, data: ComparisonInput, user: User = Depends(current_user), db: Session = Depends(db_session)):
    baseline, candidate = comparison_runs(db, project_id, user, data)
    report = compare(db, baseline, candidate, data.rules)
    item = RegressionReport(project_id=project_id, baseline_run_id=baseline.id, candidate_run_id=candidate.id,
                            outcome=report["outcome"], report_json=report)
    db.add(item)
    db.commit()
    return {"id": item.id, **report}


@app.get("/api/v1/projects/{project_id}/regressions/{report_id}")
def get_regression(project_id: str, report_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    item = owned(db, RegressionReport, report_id, project_id, user)
    return {"id": item.id, **item.report_json}


@app.post("/api/v1/projects/{project_id}/results/{result_id}/retry", status_code=202)
def retry_result(project_id: str, result_id: str, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                 user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user, True)
    result = db.get(EvaluationResult, result_id)
    original = db.get(EvaluationRun, result.run_id) if result else None
    if original is None or original.project_id != project_id:
        raise HTTPException(404, "Result not found")
    if result.status != "failed":
        raise HTTPException(409, "Only failed cases can be retried")
    if not 1 <= len(idempotency_key) <= 120:
        raise HTTPException(422, "Invalid idempotency key")
    existing = db.scalar(select(EvaluationRun).where(EvaluationRun.project_id == project_id, EvaluationRun.idempotency_key == idempotency_key))
    if existing:
        if existing.config_snapshot.get("retry_of_result_id") != result_id:
            raise HTTPException(409, "Idempotency key used for another request")
        return run_data(existing)
    snapshot = {**original.config_snapshot, "case_ids": [result.test_case_id], "retry_of_result_id": result.id}
    retry = EvaluationRun(project_id=project_id, experiment_id=original.experiment_id,
                          config_snapshot=snapshot, idempotency_key=idempotency_key, total_units=1)
    db.add(retry)
    flush_or_conflict(db)
    db.add(JobEvent(run_id=retry.id, kind="queued", message="Failed case retry queued"))
    commit_or_conflict(db)
    return run_data(retry)


@app.get("/api/v1/projects/{project_id}/dataset-versions/{version_id}/export")
def export_dataset_version(project_id: str, version_id: str, format: str = "jsonl",
                           user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    version = db.get(DatasetVersion, version_id)
    dataset = db.get(Dataset, version.dataset_id) if version else None
    if dataset is None or dataset.project_id != project_id:
        raise HTTPException(404, "Dataset version not found")
    cases = db.scalars(select(TestCase).where(TestCase.dataset_version_id == version_id).order_by(TestCase.case_key)).all()
    rows = [{"case_key": x.case_key, "user_input": x.user_input, "expected_output": x.expected_output,
             "reference_answer": x.reference_answer, "retrieved_context": x.retrieved_context,
             "relevant_document_ids": x.relevant_document_ids, "metadata": x.metadata_json} for x in cases]
    if format == "json":
        return {"version_id": version_id, "content_sha256": version.content_sha256, "cases": rows}
    if format == "jsonl":
        return Response("".join(json.dumps(row) + "\n" for row in rows), media_type="application/x-ndjson")
    if format == "csv":
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["case_key", "user_input", "expected_output", "reference_answer", "retrieved_context", "relevant_document_ids"])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: safe_csv_cell(json.dumps(row[key]) if key in ("retrieved_context", "relevant_document_ids") else row[key]) for key in writer.fieldnames})
        return Response(output.getvalue(), media_type="text/csv")
    raise HTTPException(422, "Format must be json, jsonl or csv")


class ReviewInput(BaseModel):
    verdict: str
    notes: str = Field(default="", max_length=2000)


def scoped_result(db: Session, project_id: str, result_id: str, user: User, write: bool = False):
    scoped(db, project_id, user, write)
    result = db.get(EvaluationResult, result_id)
    run = db.get(EvaluationRun, result.run_id) if result else None
    if run is None or run.project_id != project_id:
        raise HTTPException(404, "Result not found")
    return result


@app.get("/api/v1/projects/{project_id}/results/{result_id}/reviews")
def list_reviews(project_id: str, result_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped_result(db, project_id, result_id, user)
    reviews = db.scalars(select(HumanReview).where(HumanReview.result_id == result_id)).all()
    return {"items": [{"id": x.id, "verdict": x.verdict, "notes": x.notes,
                       "reviewer_user_id": x.reviewer_user_id, "updated_at": x.updated_at} for x in reviews]}


@app.put("/api/v1/projects/{project_id}/results/{result_id}/review")
def save_review(project_id: str, result_id: str, data: ReviewInput,
                user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped_result(db, project_id, result_id, user, True)
    if data.verdict not in ("correct", "incorrect", "uncertain", "requires_review"):
        raise HTTPException(422, "Invalid review verdict")
    item = db.scalar(select(HumanReview).where(HumanReview.result_id == result_id,
                                                HumanReview.reviewer_user_id == user.id))
    if item is None:
        item = HumanReview(result_id=result_id, reviewer_user_id=user.id, verdict=data.verdict, notes=data.notes)
        db.add(item)
    else:
        item.verdict, item.notes = data.verdict, data.notes
        item.updated_at = utcnow()
    db.commit()
    return {"id": item.id, "verdict": item.verdict, "notes": item.notes,
            "reviewer_user_id": user.id, "updated_at": item.updated_at}


class MemberInput(BaseModel):
    email: str
    role: str = "viewer"


class MemberRoleInput(BaseModel):
    role: str


def require_owner(db: Session, project_id: str, user: User):
    membership = require_project(db, project_id, user)
    if membership.role != "owner":
        raise HTTPException(403, "Owner role required")
    return membership


@app.get("/api/v1/projects/{project_id}/members")
def list_members(project_id: str, user: User = Depends(current_user), db: Session = Depends(db_session)):
    scoped(db, project_id, user)
    rows = db.execute(select(ProjectMember, User).join(User, User.id == ProjectMember.user_id)
                      .where(ProjectMember.project_id == project_id)).all()
    return {"items": [{"user_id": member.user_id, "email": member_user.email,
                       "display_name": member_user.display_name, "role": member.role}
                      for member, member_user in rows]}


@app.post("/api/v1/projects/{project_id}/members", status_code=201)
def add_member(project_id: str, data: MemberInput, user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_owner(db, project_id, user)
    if data.role not in ("editor", "viewer"):
        raise HTTPException(422, "New member role must be editor or viewer")
    target = db.scalar(select(User).where(User.email == data.email.strip().casefold()))
    if target is None:
        raise HTTPException(404, "Registered user not found")
    member = ProjectMember(project_id=project_id, user_id=target.id, role=data.role)
    db.add(member)
    commit_or_conflict(db)
    return {"user_id": target.id, "email": target.email, "role": member.role}


@app.patch("/api/v1/projects/{project_id}/members/{member_user_id}")
def change_member_role(project_id: str, member_user_id: str, data: MemberRoleInput,
                       user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_owner(db, project_id, user)
    project = db.get(Project, project_id)
    if member_user_id == project.owner_user_id:
        raise HTTPException(409, "Project owner role cannot be changed")
    if data.role not in ("editor", "viewer"):
        raise HTTPException(422, "Role must be editor or viewer")
    member = db.get(ProjectMember, (project_id, member_user_id))
    if member is None:
        raise HTTPException(404, "Member not found")
    member.role = data.role
    db.commit()
    return {"user_id": member_user_id, "role": member.role}


@app.delete("/api/v1/projects/{project_id}/members/{member_user_id}")
def remove_member(project_id: str, member_user_id: str,
                  user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_owner(db, project_id, user)
    project = db.get(Project, project_id)
    if member_user_id == project.owner_user_id:
        raise HTTPException(409, "Project owner cannot be removed")
    member = db.get(ProjectMember, (project_id, member_user_id))
    if member is None:
        raise HTTPException(404, "Member not found")
    db.delete(member)
    db.commit()
    return {"ok": True}


class ApiKeyInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    expires_days: int | None = Field(default=90, ge=1, le=365)


@app.get("/api/v1/auth/api-keys")
def list_api_keys(identity: tuple[User, LoginSession] = Depends(current_session),
                  db: Session = Depends(db_session)):
    user = identity[0]
    keys = db.scalars(select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc())).all()
    return {"items": [{"id": key.id, "name": key.name, "prefix": key.key_prefix,
                       "scopes": key.scopes, "expires_at": key.expires_at,
                       "last_used_at": key.last_used_at, "revoked_at": key.revoked_at}
                      for key in keys]}


@app.post("/api/v1/auth/api-keys", status_code=201)
def create_api_key(data: ApiKeyInput, identity: tuple[User, LoginSession] = Depends(current_session),
                   db: Session = Depends(db_session)):
    if not data.scopes or len(set(data.scopes)) != len(data.scopes) or set(data.scopes) - {"read", "write"}:
        raise HTTPException(422, "Scopes must be read and/or write")
    raw = "evl_" + secrets.token_urlsafe(32)
    key = ApiKey(user_id=identity[0].id, name=data.name, key_prefix=raw[:12],
                 key_hash=digest(raw), scopes=data.scopes,
                 expires_at=utcnow() + timedelta(days=data.expires_days) if data.expires_days else None)
    db.add(key)
    commit_or_conflict(db)
    return {"id": key.id, "name": key.name, "prefix": key.key_prefix,
            "scopes": key.scopes, "expires_at": key.expires_at, "api_key": raw}


@app.delete("/api/v1/auth/api-keys/{key_id}")
def revoke_api_key(key_id: str, identity: tuple[User, LoginSession] = Depends(current_session),
                   db: Session = Depends(db_session)):
    key = db.get(ApiKey, key_id)
    if key is None or key.user_id != identity[0].id:
        raise HTTPException(404, "API key not found")
    key.revoked_at = utcnow()
    db.commit()
    return {"ok": True}
