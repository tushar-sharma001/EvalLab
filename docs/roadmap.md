# Implementation roadmap and technical decisions

## Scope and acceptance gates

Each phase begins by inspecting the implementation, dependencies and blockers. Before edits, identify affected files and architectural choices. After edits, report changed files, commands actually run, test outcomes, limitations and next work. No phase is complete by document assertion alone.

| Phase | Working increment | Acceptance evidence |
| --- | --- | --- |
| 0 — planning | This review package: architecture, schema, API, feature boundaries, UI system and tasks. | Internal consistency review; no implementation or test claim. |
| 1 — foundation | Repository, FastAPI health/OpenAPI, Vite shell, migrations, registration/login/logout, secure sessions, projects and membership authorization. | Fresh setup works; auth and cross-project access tests pass. |
| 2 — evaluation MVP | Ollama adapter, model connection test, dataset import/version snapshot, prompt versions, experiment draft/start, durable worker, deterministic and performance metrics, stored results and inspector. | Automated workflow with fake provider; separately documented real Ollama smoke run. |
| 3 — analytics | Dashboard from stored records, comparison, regression rules, exports, richer inspector, embeddings if locally available. | Matched-case comparison and export round-trip tests; no fake dashboard data. |
| 4 — advanced evaluation | Judge rubric/schema, reviews, supplied RAG traces, repeated trials, distributions and compatible statistics. | Judge errors, missing labels and disagreement cases tested; methodology documented. |
| 5 — developer tooling | Python SDK, CLI, API keys, CI regression exit codes, extensible metric interface, other provider adapters. | SDK/CLI integration test against running API; exit code test. |
| 6 — readiness | Security review, accessibility, performance, Docker/Compose PostgreSQL mode, benchmark reports and polished docs. | Fresh local and container installations, representative real benchmark, full test matrix. |

## Ordered Phase 1 tasks

1. Initialize repository, license and concise README; add Python and Node tool configuration, `.env.example`, CI lint/test workflow and no committed secrets.
2. Define settings and structured request logging with redaction and request IDs. Verify compatible stable dependency versions before locking them; record the lock and runtime versions.
3. Create SQLAlchemy models and Alembic migrations for users, sessions, projects and members. Enable SQLite foreign keys; set up PostgreSQL test configuration.
4. Implement password hashing, server-side session cookies, CSRF validation, rate limits and authentication endpoints.
5. Implement project and membership endpoints with a central authorization dependency and cross-project tests.
6. Build the application shell, landing/docs/auth, workspace and project pages using real API calls, loading and error states.
7. Run unit, integration and frontend checks; test fresh install commands; update architecture and API docs if implementation differs.

## Phase 2 vertical slices

1. Model registry with encrypted credentials and real Ollama health check.
2. Validated dataset imports, immutable versions, case preview and export.
3. Prompt registry, variable validation, immutable versions and diff.
4. Experiment drafts, configuration validation and idempotent run creation.
5. Worker claim/lease/recovery, provider call, cancellation and stored outputs.
6. Deterministic metrics, unavailable states, aggregation and result inspector.
7. End-to-end automated test plus an opt-in real local-model smoke command.

## Dependency and budget policy

No dependency versions are pinned in Phase 0 because there is no runtime or lockfile to resolve against. Before Phase 1 implementation, check current Python/Node support and compatibility across FastAPI, Pydantic, SQLAlchemy, Alembic, React, Vite and test tooling. Pin an internally tested set and commit lockfiles. Optional heavyweight ML dependencies live behind extras so CPU-only deterministic evaluation installs remain practical. Ollama model downloads require an explicit user setup step. No required paid API, cloud service or credit card is introduced.

## Technical decisions and trade-offs

| Decision | Reason and limitation |
| --- | --- |
| Modular monolith | Keeps one codebase and deployable API/worker processes while preserving domain boundaries. Horizontal scaling is limited until actual demand justifies more infrastructure. |
| Durable DB queue | Avoids mandatory Redis or a paid queue. PostgreSQL supports multiple workers; SQLite mode is limited to one worker to avoid write contention. |
| Versioned complete dataset snapshots | Simplifies reproducibility and historical integrity. It uses more storage than row deltas; acceptable for small to medium local benchmarks. |
| Server-side sessions | Supports browser auth and revocation. Requires CSRF protection and session cleanup. API keys are a later, scoped interface for automation. |
| Polling first | Reliable and easy to deploy. It adds a small query load; SSE is an optimization after measuring that load. |
| Ollama first | Makes a real no-cost local model path possible. A working model and adequate local hardware are still required for model-based runs. |
| Deterministic metrics first | Gives a useful offline core with explainable outputs. Semantic and judge metrics need extra dependencies and careful interpretation. |
| No benchmark numbers in repository until run | Prevents fabricated performance claims. Starter cases will have provenance and licensing; reports will record exact execution conditions. |

## Known Phase 0 limitations

- API examples are a proposed contract, not generated OpenAPI from running code.
- The schema is a design and has not been migrated or load tested.
- Hardware needs and model performance depend on the selected local model and machine; they need measurement during the real smoke run.
- Statistical methods and minimum sample policies for Phase 4 need a dedicated methodology decision before implementation.
- Real screenshots, benchmark results and test status are unavailable because no application exists yet.

## Reproducible review command

From the current workspace, inspect the package with `Get-ChildItem -LiteralPath '.\outputs\EvalLab Phase 0'` and open its Markdown files. Phase 1 setup and test commands will be documented when those files and lockfiles exist.

