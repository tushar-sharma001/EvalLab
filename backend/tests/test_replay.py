import io
import json
import uuid

from fastapi.testclient import TestClient

from app import worker
from app.core import Base, engine
from app.main import app


def test_replay_can_advance_one_case_at_a_time(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    auth = client.post("/api/v1/auth/register", json={
        "email": "replay@example.com", "password": "testing-password-123",
    })
    assert auth.status_code == 201
    headers = {"X-CSRF-Token": auth.json()["csrf_token"]}
    project = client.post("/api/v1/projects", headers=headers, json={"name": "Replay"}).json()["id"]
    model_response = client.post(f"/api/v1/projects/{project}/models", headers=headers, json={
        "name": "Supplied outputs", "provider": "replay", "model_identifier": "dataset-output",
    })
    assert model_response.status_code == 201, model_response.text
    model = model_response.json()
    assert model["provider"] == "replay"
    dataset = client.post(f"/api/v1/projects/{project}/datasets", headers=headers,
                          json={"name": "Cases"}).json()
    rows = [
        {"case_key": "a", "user_input": "first", "expected_output": "yes",
         "metadata": {"actual_output": "yes"}},
        {"case_key": "b", "user_input": "second", "expected_output": "no"},
    ]
    raw = "\n".join(json.dumps(row) for row in rows).encode()
    version_response = client.post(
        f"/api/v1/projects/{project}/datasets/{dataset['id']}/imports",
        headers=headers, files={"file": ("cases.jsonl", io.BytesIO(raw), "application/x-ndjson")},
    )
    assert version_response.status_code == 201, version_response.text
    prompt = client.post(f"/api/v1/projects/{project}/prompts", headers=headers,
                         json={"name": "Replay", "user_template": "{{user_input}}"}).json()
    experiment = client.post(f"/api/v1/projects/{project}/experiments", headers=headers, json={
        "name": "Supplied outputs", "dataset_version_id": version_response.json()["id"],
        "prompt_version_id": prompt["current_version_id"], "model_id": model["id"],
        "metrics": ["exact_match"],
    }).json()
    run_response = client.post(
        f"/api/v1/projects/{project}/experiments/{experiment['id']}/runs",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert run_response.status_code == 202, run_response.text
    run_id = run_response.json()["id"]
    monkeypatch.setattr(worker, "generate", lambda *_: (_ for _ in ()).throw(AssertionError("network called")))
    url = f"/api/v1/projects/{project}/runs/{run_id}/advance"
    first = client.post(url, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "queued"
    assert first.json()["completed_units"] == 1
    second = client.post(url, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "completed_with_errors"
    assert second.json()["failed_units"] == 1
    results = client.get(f"/api/v1/projects/{project}/runs/{run_id}/results").json()["items"]
    assert results[0]["actual_output"] == "yes"
    assert results[0]["metrics"][0]["score"] == 1.0
    assert results[1]["status"] == "failed"
