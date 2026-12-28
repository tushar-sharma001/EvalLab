from types import SimpleNamespace

import pytest

from app import provider


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeClient:
    def __init__(self, **kwargs):
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def post(self, url, json):
        assert url == "http://localhost:11434/api/chat"
        assert json["model"] == "tiny-test"
        assert json["messages"][1]["content"] == "Question"
        return FakeResponse({"message": {"content": "Answer"}, "prompt_eval_count": 4, "eval_count": 2})

    def get(self, url):
        assert url == "http://localhost:11434/api/tags"
        return FakeResponse({"models": [{"name": "tiny-test"}]})


def test_ollama_normalization(monkeypatch):
    monkeypatch.setattr(provider.httpx, "Client", FakeClient)
    model = SimpleNamespace(endpoint="http://localhost:11434", model_identifier="tiny-test",
                            temperature=0, max_tokens=16, timeout_seconds=10)
    response = provider.generate(model, "System", "Question")
    assert response.text == "Answer"
    assert response.input_tokens == 4
    assert response.output_tokens == 2
    assert response.latency_ms >= 0
    assert provider.test_connection(model)["model_available"] is True


def test_external_ollama_host_is_rejected():
    with pytest.raises(ValueError, match="not in"):
        provider.validate_ollama_endpoint("http://example.com:11434")
