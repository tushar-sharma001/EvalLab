# Dependency compatibility

The Python direct dependencies in `backend/requirements.txt` and `backend/requirements-dev.txt` are pinned to versions resolved by GitHub Actions on Python 3.12. The frontend uses Node 22 in CI; exact direct npm versions will be pinned after the remote build reports its resolved package set. Transitive Python dependencies are not yet locked with hashes. A full lockfile and upgrade policy remain pending.

Runtime verification is the CI migration, schema drift check, Ruff check, backend tests and frontend build. A real Ollama run and PostgreSQL container smoke test are separate pending checks. Optional heavyweight embedding and judge dependencies have not been added to the core install.
