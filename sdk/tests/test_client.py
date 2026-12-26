import httpx
import pytest

from evallab import EvalLab, EvalLabError


def test_client_uses_bearer_key_and_unwraps_items():
    def handler(request):
        assert request.headers["authorization"] == "Bearer evl_test"
        assert request.url.path == "/api/v1/projects"
        return httpx.Response(200, json={"items": [{"id": "p1"}]})

    with EvalLab("https://example.test", "evl_test", transport=httpx.MockTransport(handler)) as client:
        assert client.projects() == [{"id": "p1"}]


def test_client_reports_api_error():
    def handler(request):
        return httpx.Response(403, json={"error": {"message": "Read only"}})

    with EvalLab("https://example.test", "evl_test", transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(EvalLabError, match="Read only") as error:
            client.start_run("p1", "e1")
        assert error.value.status_code == 403


def test_regression_request_and_outcome():
    def handler(request):
        assert request.url.path == "/api/v1/projects/p1/regressions"
        assert request.read().decode().find('"baseline_run_id":"b1"') > -1
        return httpx.Response(201, json={"outcome": "fail"})

    with EvalLab("https://example.test", "evl_test", transport=httpx.MockTransport(handler)) as client:
        assert client.regression_check("p1", "b1", "c1", [{"metric": "exact_match"}])["outcome"] == "fail"
