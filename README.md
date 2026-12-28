# EvalLab

**Evaluate before you deploy.** EvalLab is a local-first LLM evaluation platform under active development. The current slice can register users, isolate projects, configure local Ollama models, import versioned datasets, version prompts, run background evaluations, compute deterministic scores, inspect stored results, retry failed cases, compare runs with regression rules, and export JSON, JSONL, CSV or printable HTML reports. It contains no fabricated benchmark results.

## Hosted status

The [Vercel frontend](https://evallab-web.vercel.app) and FastAPI service are deployed. The hosted database and run execution are still being connected; the site reports this state until the API readiness check succeeds. See [hosting setup](docs/hosting.md). No paid model API is configured.

## Run locally

Requires Python 3.12+, Node 22+, and Ollama only for model-based runs. Ollama is not installed or downloaded automatically. Install a CPU-compatible model using Ollama's own instructions, then use its exact model ID in EvalLab.

```bash
cd backend
python -m venv .venv
# Activate the virtual environment for your shell.
python -m pip install -r requirements.txt
python -m alembic upgrade head
uvicorn app.main:app --reload
```

In a second shell:

```bash
cd backend
python -m app.worker
```

In a third shell:

```bash
cd apps/web
npm install
npm run dev
```

Open `http://localhost:5173`. API docs are at `http://localhost:8000/docs`. SQLite is the default. The worker is required to execute queued runs. Start with one worker when using SQLite.

## Container deployment

Copy `.env.example` to `.env`, set a unique `POSTGRES_PASSWORD`, then run `docker compose up --build`. Open `http://localhost:8080`. The Compose stack includes PostgreSQL, a migration job, API, worker and web frontend. To use host Ollama from containers, configure its binding explicitly and add a model with endpoint `http://host.docker.internal:11434`. This is an external configuration step; Compose never downloads a model. Set `EVALLAB_COOKIE_SECURE=true` and serve HTTPS behind a trusted reverse proxy for non-local deployment. The container path has not yet been smoke tested against a real Ollama installation.

## Dataset format

CSV, JSON and JSONL imports require `user_input`; optional fields are `case_key`, `expected_output`, `reference_answer`, and JSON `metadata`. Each import creates a complete immutable version. Example CSV:

```csv
case_key,user_input,expected_output
qa-1,What is 2+2?,4
```

No private data is sent outside your machine when using loopback Ollama. Confirm the model endpoint and local Ollama configuration before using sensitive datasets.

## Verify

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m pytest -q
cd ../apps/web
npm install
npm run build
```

CI runs these checks on GitHub. See [current implementation](docs/current-implementation.md), [architecture](docs/architecture.md), [database design](docs/database.md), [API contract](docs/api.md), [metric methodology](docs/metrics.md), and [roadmap](docs/roadmap.md).

## API keys and CLI

Create a key with both read and write scopes in Settings to run evaluations from the CLI. The raw value is shown once. Keys inherit the account's project memberships and expire after 90 days by default. To use the Python CLI:

```bash
python -m pip install -e sdk
export EVALLAB_API_KEY=evl_...  # In PowerShell: $env:EVALLAB_API_KEY = 'evl_...'
evallab projects
evallab --project PROJECT_ID datasets list
evallab --project PROJECT_ID experiments run --config experiment.yaml
evallab --project PROJECT_ID experiments process RUN_ID
evallab --project PROJECT_ID experiments status RUN_ID
```

The experiment YAML needs `name`, `dataset_version_id`, `prompt_version_id`, `model_id`, and `metrics`. A regression rules YAML needs a `rules` list. `regressions check` exits with code 1 when the outcome is not pass.

## Free replay evaluations

For evaluations without a model API, create a model with the **Dataset outputs** provider. Import JSON or JSONL cases that include `metadata.actual_output`, alongside `user_input` and optional `expected_output`. Create an experiment as usual, start the run, then choose **Process remaining cases** in Results or run `evallab --project PROJECT_ID experiments process RUN_ID`. The results come solely from the supplied outputs; no model is called.

## Current limitations

This is an initial working slice, not the full product specification. It currently supports one Ollama model per experiment, one trial per case and nineteen deterministic, lexical and retrieval metrics. RAG faithfulness judges, LLM judges, other providers, and a real Ollama smoke run are pending. The design documents describe the target architecture; the running API is authoritative for implemented endpoints. Provider errors are stored per case. A local model and sufficient hardware are required to execute a model-based run.

## License

MIT; see [LICENSE](LICENSE).
