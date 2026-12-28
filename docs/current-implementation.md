# Current implementation status

This document distinguishes implemented behavior from the Phase 0 target design.

## Implemented

- Browser registration, login/logout, Argon2 password hashes, hashed session and CSRF tokens, persistent login attempt limits, project membership roles and request IDs.
- Local Ollama model configurations and real connection tests. The replay provider evaluates user-supplied `metadata.actual_output` without network calls. Only configured local Ollama hosts are accepted; no external provider credential flow exists yet.
- CSV/JSON/JSONL case imports with size limits, duplicate detection and immutable versions. Supplied retrieval traces and document relevance labels are accepted.
- Prompt templates with validated variables, immutable versions and a side-by-side UI.
- Experiment creation, idempotent run start, separate database-backed worker, one-case on-demand advancement for serverless hosts, progress polling, cancellation, retry runs for failed cases, and persisted outputs.
- Exact, normalized and case-insensitive matching; JSON validity, JSON Schema, required-field completeness, numeric tolerance, length, keyword and forbidden-content checks; token precision, recall, F1 and ROUGE-L; timeout-bounded regex matching. Missing required reference fields produce unavailable scores.
- Precision@K, Recall@K, reciprocal rank and nDCG over labelled retrieval traces. Missing labels produce unavailable scores.
- Run comparison with version compatibility warnings, paired case changes, P95 latency, configurable regression checks and persisted reports.
- Human review annotations stored separately from automatic metric scores.
- JSON, JSONL, CSV and printable HTML run exports; JSON/JSONL/CSV dataset version exports.
- Dashboard aggregates and charts calculated from stored results, including model, dataset, metric version, latency and category denominators.
- Read and write scoped API keys with expiry and revocation, plus a Python SDK and CLI for running experiments and regression checks.
- React interface for core workflow and small synthetic invoice and retrieval fixtures.

## Pending from the target specification

Profile and session management, multiple models and repeated trials per experiment, richer deterministic metrics, embeddings and advanced similarity, RAG faithfulness and answer relevance judges, model judges, statistical intervals, full analytics and real benchmark reports. The GitHub CI Compose stack starts PostgreSQL, migrations, API, worker and web and passes a live health request. A real Ollama smoke run is not yet verified. Full frontend accessibility and security review remain pending.

## Methodology cautions

Exact string matching can mark semantically identical JSON documents as different. Token F1 measures lexical overlap, not factual correctness. JSON Schema scores apply only when a schema is explicitly configured. P95 is the nearest-rank percentile of observed successful request latencies; the UI shows sample counts. Comparison uses paired case keys only when dataset versions are identical. A rule with missing evidence is inconclusive, not a pass.
