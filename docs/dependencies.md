# Dependency compatibility

The Python direct dependencies in `backend/requirements.txt` and `backend/requirements-dev.txt` are pinned to versions resolved by GitHub Actions on Python 3.12. The frontend uses Node 22 in CI. Direct npm dependencies are pinned to versions from a successful GitHub frontend build. Transitive Python dependencies are not yet locked with hashes. A full lockfile and upgrade policy remain pending.

Runtime verification is the CI migration, schema drift check, Ruff check, backend tests and frontend build. GitHub CI verifies a PostgreSQL Compose startup and live API health request. A real Ollama run remains a separate pending check. Optional heavyweight embedding and judge dependencies have not been added to the core install.
