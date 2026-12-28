from __future__ import annotations

import uuid
from typing import Any

import httpx


class EvalLabError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class EvalLab:
    """API-key client. Project membership and key scopes are enforced by the server."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 30.0,
                 transport: httpx.BaseTransport | None = None):
        if not api_key.startswith("evl_"):
            raise ValueError("Expected an EvalLab API key beginning with evl_")
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v1/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    def __enter__(self) -> "EvalLab":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._client.request(method, path.lstrip("/"), **kwargs)
        if response.is_error:
            try:
                body = response.json()
                message = body.get("error", {}).get("message") or body.get("detail")
            except (ValueError, AttributeError):
                message = None
            raise EvalLabError(response.status_code, str(message or response.reason_phrase))
        if not response.content:
            return None
        if "json" in response.headers.get("content-type", ""):
            return response.json()
        return response.text

    def projects(self) -> list[dict]:
        return self._request("GET", "projects")["items"]

    def datasets(self, project_id: str) -> list[dict]:
        return self._request("GET", f"projects/{project_id}/datasets")["items"]

    def experiments(self, project_id: str) -> list[dict]:
        return self._request("GET", f"projects/{project_id}/experiments")["items"]

    def create_experiment(self, project_id: str, config: dict) -> dict:
        return self._request("POST", f"projects/{project_id}/experiments", json=config)

    def start_run(self, project_id: str, experiment_id: str, idempotency_key: str | None = None) -> dict:
        return self._request("POST", f"projects/{project_id}/experiments/{experiment_id}/runs",
                             headers={"Idempotency-Key": idempotency_key or str(uuid.uuid4())})

    def run_status(self, project_id: str, run_id: str) -> dict:
        return self._request("GET", f"projects/{project_id}/runs/{run_id}")

    def advance_run(self, project_id: str, run_id: str) -> dict:
        return self._request("POST", f"projects/{project_id}/runs/{run_id}/advance")

    def results(self, project_id: str, run_id: str, limit: int = 50, offset: int = 0) -> dict:
        return self._request("GET", f"projects/{project_id}/runs/{run_id}/results",
                             params={"limit": limit, "offset": offset})

    def export(self, project_id: str, run_id: str, format: str = "json") -> Any:
        if format not in {"json", "jsonl", "csv", "html"}:
            raise ValueError("format must be json, jsonl, csv, or html")
        return self._request("GET", f"projects/{project_id}/runs/{run_id}/export",
                             params={"format": format})

    def regression_check(self, project_id: str, baseline_run_id: str,
                         candidate_run_id: str, rules: list[dict]) -> dict:
        return self._request("POST", f"projects/{project_id}/regressions",
                             json={"baseline_run_id": baseline_run_id,
                                   "candidate_run_id": candidate_run_id, "rules": rules})
