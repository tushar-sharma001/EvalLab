# Architecture and feature specification

## Product boundary

EvalLab is a local-first, multi-project LLM evaluation application. Its primary object is a **run**: an immutable experiment configuration applied to an immutable dataset version and prompt version, producing persisted model outputs, metric results and execution events. A project owns all configurations and data. Every project resource is authorized through project membership.

The system does not build a RAG pipeline. It evaluates supplied retrieval traces. It never presents a model judgment as verified truth. Empty analytics are shown when no run data exists.

## Modular monolith

```mermaid
flowchart LR
  UI[React and TypeScript SPA] --> API[FastAPI /api/v1]
  API --> Auth[Session and authorization]
  API --> Services[Application services]
  Services --> DB[(SQLite or PostgreSQL)]
  Services --> Queue[Persistent job records]
  Worker[Separate Python worker] --> Queue
  Worker --> Engine[Evaluation engine]
  Engine --> Providers[Provider adapters]
  Providers --> Ollama[Local Ollama]
  Providers --> Optional[Optional external endpoints]
  Engine --> Metrics[Metric plugins]
  Worker --> DB
  UI --> Progress[Run events and progress polling]
  Progress --> API
```

| Boundary | Responsibility |
| --- | --- |
| Presentation | Accessible forms, tables, result inspection, empty states, charts from API records. |
| REST API | Validation, authorization, idempotency, pagination, request IDs, consistent errors. |
| Services | Dataset versioning, experiment configuration, run orchestration, comparisons and exports. |
| Evaluation engine | Trial execution, prompt rendering, metric dependency checks, normalized results. |
| Provider adapters | Connectivity, generation, optional streaming, usage normalization, typed failures. |
| Worker | Durable claim, heartbeat, timeout, cancellation, recovery and event writing. |
| Persistence | SQLAlchemy models, Alembic migrations, transactions and constrained queries. |
| Reporting | Aggregation, compatible comparisons and reproducible exports. |

## Execution lifecycle

1. The API validates membership, a selected dataset and prompt version, models, metrics, limits and provider data destination. It stores an experiment draft.
2. `POST /experiments/{id}/runs` starts a transaction. A unique project-scoped idempotency key prevents duplicate creation. The transaction freezes the complete run configuration, creates the run and a queued job event.
3. A worker claims a queued or stale job. PostgreSQL uses row locking with `SKIP LOCKED`; SQLite local mode uses a short write transaction and a single worker. A lease and heartbeat make crashed jobs recoverable.
4. The worker renders each case and trial, calls the provider with explicit timeouts, stores the provider response or normalized error, computes eligible metrics, commits progress and checks cancellation between units of work.
5. Missing metric inputs yield `unavailable` with a reason. Provider failures yield recorded failed attempts. A retry creates a new attempt linked to the original case; original results remain auditable.
6. Terminal state is derived from completed, failed and cancelled work: `completed`, `completed_with_errors`, `failed` or `cancelled`. A reaper returns expired leased work to the queue up to a configured attempt limit, then marks it failed.
7. The UI polls run status and events using a cursor. SSE can be added after polling proves sufficient; polling keeps local deployment simple.

Cancellation is cooperative, so an in-flight provider request may finish or hit its timeout before the worker stops. Each provider call has a request timeout; a run also has a wall-clock deadline. Persist events before publishing progress. Run state transitions are guarded in the database to avoid duplicate finalization.

## Provider contract

`generate(request) -> NormalizedResponse`, `stream(request) -> async chunks` when supported, and `test_connection() -> HealthResult`. `NormalizedResponse` contains text, provider-reported or estimated token counts with provenance, time to first token when measurable, generation and total latency, model identifier and raw-response metadata after secret redaction. Errors have stable categories: authentication, connectivity, timeout, rate limit, invalid response and provider failure.

Ollama is the first real adapter. Optional adapters must keep evaluation data local unless users configure and acknowledge an external destination. Credentials are encrypted at rest with an operator-supplied key; the key is never stored in the database or exports. Configurable HTTP endpoints are checked against an explicit allowlist, resolved addresses and redirect targets to reduce SSRF risk. The default local allowlist covers loopback and configured Ollama hosts; cloud hosts require deliberate configuration.

## Metric contract

Each metric declares a stable ID, semantic version, description, kind, required fields, range, better direction, methodology, optional dependencies and failure behavior. The metric returns `status` (`scored`, `unavailable`, `error`), score or pass/fail, explanation, duration, version and diagnostics. Invalid inputs never silently become zero. Scores are stored per result and aggregated only over eligible, scored results; reports show the denominator.

Initial deterministic metrics: exact, normalized and case-insensitive match; keywords; regex; JSON validity and schema compliance; required fields; numeric tolerance; length; forbidden patterns; token precision, recall and F1; ROUGE-L. BLEU, embeddings, BERTScore, judges and RAG metrics are added with separate methodology and dependency gates. Performance metrics use measured timings and explicit token provenance. Cost is unavailable without a pricing configuration. Semantic similarity is labelled similarity, never factual correctness.

Judge prompts must delimit untrusted test content and require schema-validated structured output. Store judge model, parameters, rubric version and raw response. Human review is a separate record and never changes automatic scores.

## Comparison and reproducibility

Comparison pairs results by immutable test case ID and trial policy. It flags different dataset versions, metric versions, prompt versions, model settings and missing pairs. A regression rule has metric, comparator, threshold, scope and severity. A comparison only produces paired statistics when IDs and metric methods are compatible. Run exports include configuration, version IDs and hashes, metric definitions, environment, aggregate denominators, failures and known limitations, while excluding secrets.

## Local and container deployment

- Local: Vite frontend, FastAPI API, separate Python worker, SQLite, user-installed Ollama and an explicitly pulled model. The deterministic engine remains usable without Ollama.
- Container: frontend and backend images, worker service and PostgreSQL in Compose with persistent volumes and health checks. Ollama remains an optional host or separately operated service; no model is downloaded automatically.
- CPU usage is supported for small local models; larger models and embeddings need more memory and may benefit from a GPU. Exact hardware guidance must be measured against a selected model, not guessed as a universal minimum.

## Planned repository layout

```text
evallab/
  apps/web/src/{components,features,pages,hooks,lib,types}/
  backend/app/{api,core,models,schemas,services,repositories,providers,evaluation,workers}/
  backend/{migrations,tests}/
  sdk/
  benchmarks/{datasets,configurations,reports}/
  docs/{architecture,decisions,evaluation-methodology}/
  scripts/
  .github/workflows/
  docker-compose.yml
  .env.example
  README.md
  LICENSE
```

The first implementation keeps packages small and grouped by domain. SDK, advanced benchmarks and deployment files appear in their planned phases rather than as empty scaffolding.

