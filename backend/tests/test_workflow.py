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
    dashboard = client.get(f"/api/v1/projects/{pid}/dashboard").json()
    assert dashboard["total_runs"] == 1
    assert dashboard["evaluated_cases"] == 2
    assert dashboard["latency_percentiles_ms"]["p95"] == 12.0
    assert dashboard["model_comparison"][0]["count"] == 2
    results = client.get(f"/api/v1/projects/{pid}/runs/{run_id}/results").json()["items"]
    assert len(results) == 2
    assert all(r["metrics"][0]["score"] == 1.0 for r in results)
    assert all(r["metrics"][1]["score"] == 0.0 for r in results)

    review_url = f"/api/v1/projects/{pid}/results/{results[0]['id']}/review"
    manual = client.put(review_url, headers=headers_a, json={"verdict": "correct", "notes": "Checked against source"})
    assert manual.status_code == 200, manual.text
    assert client.get(f"/api/v1/projects/{pid}/results/{results[0]['id']}/reviews").json()["items"][0]["verdict"] == "correct"
    assert client.get(f"/api/v1/projects/{pid}/results/{results[0]['id']}").json()["metrics"] == results[0]["metrics"]
    report = client.get(f"/api/v1/projects/{pid}/runs/{run_id}/export").json()
    assert len(report["results"]) == 2
    assert any(row["human_reviews"] and row["human_reviews"][0]["verdict"] == "correct" for row in report["results"])
    assert report["results"][0]["model_config"]["model_identifier"] == "test-model"
    assert "password" not in str(report).lower()

    old_snapshot = client.get(f"/api/v1/projects/{pid}/runs/{run_id}").json()["config_snapshot"]
    newer_prompt = client.post(f"/api/v1/projects/{pid}/prompts/{prompt['id']}/versions", headers=headers_a,
                               json={"user_template": "Changed: {{user_input}}"})
    assert newer_prompt.status_code == 201
    newer_dataset = client.post(f"/api/v1/projects/{pid}/datasets/{dataset['id']}/imports",
                                headers=headers_a, files={"file": ("new.csv", io.BytesIO(b"case_key,user_input,expected_output\n3,new,answer\n"), "text/csv")})
    assert newer_dataset.status_code == 201
    assert client.get(f"/api/v1/projects/{pid}/runs/{run_id}").json()["config_snapshot"] == old_snapshot
    assert len(client.get(f"/api/v1/projects/{pid}/runs/{run_id}/results").json()["items"]) == 2

    changed = client.post(run_url, headers={**headers_a, "Idempotency-Key": str(uuid.uuid4())})
    assert changed.status_code == 202
    changed_id = changed.json()["id"]
    monkeypatch.setattr(worker, "generate", lambda model, system, user: Generation("different", 25.0, 3, 1))
    assert worker.process_one()
    comparison = client.post(f"/api/v1/projects/{pid}/regressions", headers=headers_a,
                             json={"baseline_run_id": run_id, "candidate_run_id": changed_id,
                                   "rules": [{"kind": "min_mean", "metric_id": "exact_match", "value": 1.0},
                                             {"kind": "no_new_failures"}]})
    assert comparison.status_code == 201, comparison.text
    report = comparison.json()
    assert report["outcome"] == "fail"
    assert report["metric_changes"]["exact_match"]["delta"] == -1.0
    assert client.get(f"/api/v1/projects/{pid}/regressions/{report['id']}").status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/runs/{run_id}/export?format=csv").status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/runs/{run_id}/export?format=jsonl").status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/runs/{run_id}/export?format=html").status_code == 200

    failed = client.post(run_url, headers={**headers_a, "Idempotency-Key": str(uuid.uuid4())})
    failed_id = failed.json()["id"]
    def fail_provider(model, system, user):
        raise RuntimeError("provider unavailable")
    monkeypatch.setattr(worker, "generate", fail_provider)
    assert worker.process_one()
    failed_results = client.get(f"/api/v1/projects/{pid}/runs/{failed_id}/results").json()["items"]
    assert all(item["status"] == "failed" for item in failed_results)
    retry = client.post(f"/api/v1/projects/{pid}/results/{failed_results[0]['id']}/retry",
                        headers={**headers_a, "Idempotency-Key": str(uuid.uuid4())})
    assert retry.status_code == 202, retry.text
    monkeypatch.setattr(worker, "generate", lambda model, system, user: Generation("world", 10.0, 3, 1))
    assert worker.process_one()
    retry_run = client.get(f"/api/v1/projects/{pid}/runs/{retry.json()['id']}").json()
    assert retry_run["completed_units"] == 1


def test_login_is_rate_limited():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    for _ in range(5):
        response = client.post("/api/v1/auth/login", json={"email": "missing@example.com", "password": "wrong-password-123"})
        assert response.status_code == 401
    blocked = client.post("/api/v1/auth/login", json={"email": "missing@example.com", "password": "wrong-password-123"})
    assert blocked.status_code == 429
    assert "X-Request-ID" in blocked.headers
    assert blocked.json()["error"]["code"] == "http_error"


def test_project_member_permissions():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    client = TestClient(app)
    owner = client.post("/api/v1/auth/register", json={"email": "owner@example.com", "password": "testing-password-123"}).json()
    owner_cookie = client.cookies.get("evallab_session")
    project = client.post("/api/v1/projects", headers={"X-CSRF-Token": owner["csrf_token"]},
                          json={"name": "Shared"}).json()
    member = client.post("/api/v1/auth/register", json={"email": "viewer@example.com", "password": "testing-password-123"}).json()
    member_cookie = client.cookies.get("evallab_session")
    client.cookies.set("evallab_session", owner_cookie)
    added = client.post(f"/api/v1/projects/{project['id']}/members",
                        headers={"X-CSRF-Token": owner["csrf_token"]},
                        json={"email": "viewer@example.com", "role": "viewer"})
    assert added.status_code == 201
    client.cookies.set("evallab_session", member_cookie)
    assert client.get(f"/api/v1/projects/{project['id']}").status_code == 200
    forbidden = client.post(f"/api/v1/projects/{project['id']}/models",
                            headers={"X-CSRF-Token": member["csrf_token"]},
                            json={"name": "Denied", "model_identifier": "tiny"})
    assert forbidden.status_code == 403
    client.cookies.set("evallab_session", owner_cookie)
    changed = client.patch(f"/api/v1/projects/{project['id']}/members/{added.json()['user_id']}",
                           headers={"X-CSRF-Token": owner["csrf_token"]}, json={"role": "editor"})
    assert changed.status_code == 200
    client.cookies.set("evallab_session", member_cookie)
    allowed = client.post(f"/api/v1/projects/{project['id']}/models",
                          headers={"X-CSRF-Token": member["csrf_token"]},
                          json={"name": "Allowed", "model_identifier": "tiny"})
    assert allowed.status_code == 201, allowed.text


def test_api_key_scopes_and_revocation():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    browser = TestClient(app)
    account = browser.post("/api/v1/auth/register", json={"email": "keyuser@example.com", "password": "testing-password-123"}).json()
    csrf = {"X-CSRF-Token": account["csrf_token"]}
    read_key = browser.post("/api/v1/auth/api-keys", headers=csrf,
                            json={"name": "CI read", "scopes": ["read"]}).json()
    assert read_key["api_key"].startswith("evl_")
    assert "api_key" not in str(browser.get("/api/v1/auth/api-keys").json())
    automation = TestClient(app)
    read_header = {"Authorization": "Bearer " + read_key["api_key"]}
    assert automation.get("/api/v1/projects", headers=read_header).status_code == 200
    assert automation.post("/api/v1/projects", headers=read_header, json={"name": "No"}).status_code == 403
    write_key = browser.post("/api/v1/auth/api-keys", headers=csrf,
                             json={"name": "CI write", "scopes": ["read", "write"]}).json()
    write_header = {"Authorization": "Bearer " + write_key["api_key"]}
    assert automation.post("/api/v1/projects", headers=write_header, json={"name": "Yes"}).status_code == 201
    assert browser.delete(f"/api/v1/auth/api-keys/{write_key['id']}", headers=csrf).status_code == 200
    assert automation.get("/api/v1/projects", headers=write_header).status_code == 401
