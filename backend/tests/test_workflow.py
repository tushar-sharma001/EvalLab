import io
import uuid

from fastapi.testclient import TestClient

from app.core import Base, engine
from app.main import app
from app.provider import Generation
from app import worker


def test_project_isolation_and_evaluation(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)

    def register(email):
        response = client.post("/api/v1/auth/register", json={"email": email, "password": "testing-password-123"})
        assert response.status_code == 201, response.text
        return response.json()["csrf_token"]

    csrf_a = register("a@example.com")
    a_cookie = client.cookies.get("evallab_session")
    headers_a = {"X-CSRF-Token": csrf_a}
    project = client.post("/api/v1/projects", headers=headers_a, json={"name": "Invoices"}).json()
    pid = project["id"]
    model = client.post(f"/api/v1/projects/{pid}/models", headers=headers_a,
                        json={"name": "Local", "endpoint": "http://localhost:11434", "model_identifier": "test-model"}).json()
    dataset = client.post(f"/api/v1/projects/{pid}/datasets", headers=headers_a, json={"name": "Cases"}).json()
    raw = b'case_key,user_input,expected_output\n1,hello,world\n2,hi,world\n'
    version_response = client.post(f"/api/v1/projects/{pid}/datasets/{dataset['id']}/imports",
                                   headers=headers_a, files={"file": ("cases.csv", io.BytesIO(raw), "text/csv")})
    assert version_response.status_code == 201, version_response.text
    version = version_response.json()
    prompt = client.post(f"/api/v1/projects/{pid}/prompts", headers=headers_a,
                         json={"name": "Simple", "user_template": "{{user_input}}"}).json()
    experiment_response = client.post(f"/api/v1/projects/{pid}/experiments", headers=headers_a,
                                      json={"name": "Baseline", "dataset_version_id": version["id"],
                                            "prompt_version_id": prompt["current_version_id"],
                                            "model_id": model["id"], "metrics": ["exact_match", "json_validity"]})
    assert experiment_response.status_code == 201, experiment_response.text
    experiment = experiment_response.json()
    key = str(uuid.uuid4())
    run_url = f"/api/v1/projects/{pid}/experiments/{experiment['id']}/runs"
    started = client.post(run_url, headers={**headers_a, "Idempotency-Key": key})
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    assert client.post(run_url, headers={**headers_a, "Idempotency-Key": key}).json()["id"] == run_id

    csrf_b = register("b@example.com")
    assert client.get(f"/api/v1/projects/{pid}/runs/{run_id}").status_code == 404
    assert client.post(run_url, headers={"X-CSRF-Token": csrf_b, "Idempotency-Key": str(uuid.uuid4())}).status_code == 404

    client.cookies.set("evallab_session", a_cookie)
    monkeypatch.setattr(worker, "generate", lambda model, system, user: Generation("world", 12.0, 3, 1))
    assert worker.process_one()
    run = client.get(f"/api/v1/projects/{pid}/runs/{run_id}").json()
    assert run["status"] == "completed"
    assert run["completed_units"] == 2
    results = client.get(f"/api/v1/projects/{pid}/runs/{run_id}/results").json()["items"]
    assert len(results) == 2
    assert all(r["metrics"][0]["score"] == 1.0 for r in results)
    assert all(r["metrics"][1]["score"] == 0.0 for r in results)
    report = client.get(f"/api/v1/projects/{pid}/runs/{run_id}/export").json()
    assert len(report["results"]) == 2
    assert "password" not in str(report).lower()
