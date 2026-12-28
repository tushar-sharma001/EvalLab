# API contract — proposed `/api/v1`

## Shared behavior

JSON requests and responses use snake_case. IDs are UUID strings. Timestamps are ISO 8601 UTC. List endpoints accept `limit` (default 25, max 100), `cursor`, documented filters and a fixed allowlist of sort keys. A response returns `items` and `next_cursor`. All project routes resolve project membership before returning a resource; inaccessible resources return 404 to avoid revealing private IDs.

Authentication uses a same-origin HttpOnly, Secure cookie in deployed environments and a CSRF token header on mutating requests. Local HTTP development can disable only the Secure cookie attribute. API keys use a bearer token and scopes. CORS defaults to the configured frontend origin, not `*`. Request IDs appear in `X-Request-ID` and error bodies. Mutating endpoints validate content type and input limits. Dataset imports have byte, row and field size limits and validate CSV/JSON/JSONL before committing a version.

Error shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Dataset contains duplicate case IDs",
    "details": [{"field": "case_key", "row": 14}],
    "request_id": "..."
  }
}
```

Errors use 400 invalid request, 401 unauthenticated, 403 forbidden for known membership but insufficient role, 404 unknown or inaccessible resource, 409 conflict, 413 too large, 422 schema validation, 429 rate limit and 503 provider unavailable where appropriate. Validation details never include credentials or full private input.

## Endpoint inventory

| Method and path | Purpose | Minimum role |
| --- | --- | --- |
| `POST /auth/register`, `POST /auth/login`, `POST /auth/logout` | Session lifecycle; registration and login rate limited. | Public / user |
| `GET /auth/me`, `GET /auth/csrf` | Profile and CSRF token. | User |
| `PATCH /auth/me` | Display name and password change with reauthentication. | User |
| `GET /projects`, `POST /projects` | List memberships and create a project. | User |
| `GET/PATCH/DELETE /projects/{project_id}` | Project detail, edit, explicit deletion workflow. | Viewer / editor / owner |
| `GET/POST /projects/{project_id}/members` | List/add project members. | Viewer / owner |
| `PATCH/DELETE /projects/{project_id}/members/{user_id}` | Change role/remove member. | Owner |
| `GET /model-providers` | Installed adapter capabilities. | User |
| `GET/POST /projects/{project_id}/models` | List/create model configurations. | Viewer / editor |
| `GET/PATCH/DELETE /projects/{project_id}/models/{model_id}` | Model config; secret fields always redacted. | Viewer / editor |
| `POST /projects/{project_id}/models/{model_id}/connection-test` | Real provider health check with timeout. | Editor |
| `GET/POST /projects/{project_id}/datasets` | List/create datasets. | Viewer / editor |
| `GET/PATCH/DELETE /projects/{project_id}/datasets/{dataset_id}` | Dataset metadata and delete restrictions. | Viewer / editor |
| `POST /projects/{project_id}/datasets/{dataset_id}/imports` | Multipart CSV/JSON/JSONL validation and immutable version creation. | Editor |
| `GET /projects/{project_id}/datasets/{dataset_id}/versions` | Version list. | Viewer |
| `GET /projects/{project_id}/dataset-versions/{version_id}` | Version schema, stats and hash. | Viewer |
| `GET /projects/{project_id}/dataset-versions/{version_id}/cases` | Search/filter/paginate cases. | Viewer |
| `GET /projects/{project_id}/dataset-versions/{version_id}/export?format=csv|json|jsonl` | Exact version export. | Viewer |
| `POST /projects/{project_id}/datasets/{dataset_id}/duplicate` | Duplicate into a new dataset. | Editor |
| `GET/POST /projects/{project_id}/prompts` | Prompt registry. | Viewer / editor |
| `GET/PATCH/DELETE /projects/{project_id}/prompts/{prompt_id}` | Prompt metadata. | Viewer / editor |
| `POST /projects/{project_id}/prompts/{prompt_id}/versions` | Validate variables and create immutable version. | Editor |
| `GET /projects/{project_id}/prompts/{prompt_id}/versions` | Prompt history. | Viewer |
| `GET /projects/{project_id}/prompt-versions/{version_id}` | Version detail. | Viewer |
| `GET /projects/{project_id}/prompts/{prompt_id}/diff?from=...&to=...` | Side-by-side source lines and change metadata. | Viewer |
| `GET /metrics` | Installed metric definitions, versions and requirements. | User |
| `GET/POST /projects/{project_id}/experiments` | List/create experiment drafts. | Viewer / editor |
| `GET/PATCH/DELETE /projects/{project_id}/experiments/{experiment_id}` | Draft management and immutable run history. | Viewer / editor |
| `POST /projects/{project_id}/experiments/{experiment_id}/clone` | Copy a draft configuration. | Editor |
| `POST /projects/{project_id}/experiments/{experiment_id}/runs` | Start a run; requires `Idempotency-Key`. Returns 202 and run URL. | Editor |
| `GET /projects/{project_id}/runs` | Filter/sort runs. | Viewer |
| `GET /projects/{project_id}/runs/{run_id}` | State, progress, frozen configuration and aggregate summary. | Viewer |
| `GET /projects/{project_id}/runs/{run_id}/events?after=...` | Incremental progress polling. | Viewer |
| `POST /projects/{project_id}/runs/{run_id}/cancel` | Request cooperative cancellation. | Editor |
| `GET /projects/{project_id}/runs/{run_id}/results` | Paginated per-case/model/trial results with filters. | Viewer |
| `GET /projects/{project_id}/results/{result_id}` | Full inspector detail, scores and retry history. | Viewer |
| `POST /projects/{project_id}/results/{result_id}/retry` | Queue another attempt for a failed unit. | Editor |
| `GET/PUT /projects/{project_id}/results/{result_id}/review` | Own review record; owner can view all reviews. | Viewer / editor |
| `POST /projects/{project_id}/comparisons` | Compare two completed project runs; return compatibility warnings. | Viewer |
| `POST /projects/{project_id}/regressions` | Persist threshold rules and calculated report. | Editor |
| `GET /projects/{project_id}/regressions/{report_id}` | Report detail and paired case changes. | Viewer |
| `GET /projects/{project_id}/runs/{run_id}/export?format=json|jsonl|csv|html` | Reproducible report with no credentials. | Viewer |
| `GET /projects/{project_id}/dashboard` | Actual run aggregates and missing-data flags. | Viewer |
| `GET /health/live`, `GET /health/ready` | Process and dependency status. | Public |

## Core request examples

Create a draft:

```json
{
  "name": "Invoice extraction baseline",
  "dataset_version_id": "UUID",
  "prompt_version_id": "UUID",
  "model_ids": ["UUID"],
  "metrics": [{"id": "json_validity", "version": "1.0.0", "config": {}}],
  "thresholds": [{"metric_id": "json_validity", "operator": ">=", "value": 1.0}],
  "max_concurrency": 2,
  "request_timeout_seconds": 60,
  "run_timeout_seconds": 3600,
  "trials": 1,
  "seed": null
}
```

Run response (`202 Accepted`):

```json
{
  "id": "UUID",
  "status": "queued",
  "total_units": 12,
  "completed_units": 0,
  "failed_units": 0,
  "config_sha256": "HEX_SHA256",
  "links": {"self": "/api/v1/projects/UUID/runs/UUID"}
}
```

The idempotency key is scoped to a project and retained with the run. Reusing a key with the same request returns the original run; a different request with that key returns 409. A draft edit after a run starts cannot change its snapshot. `GET /runs/{id}/events` returns ordered event IDs so the client can resume polling without losing progress.

## OpenAPI and compatibility

FastAPI generates `/openapi.json` and interactive docs. Schema examples are checked against actual Pydantic models in API tests. Breaking response or meaning changes require a new API version; additive fields may be introduced within v1. The documented response schema is the source for a typed frontend client and later Python SDK.

