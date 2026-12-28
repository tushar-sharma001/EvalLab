from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.core import OLLAMA_HOSTS


def validate_ollama_endpoint(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Ollama endpoint must be a plain http origin")
    host = parsed.hostname
    if not host or host not in OLLAMA_HOSTS:
        raise ValueError("Ollama host is not in EVALLAB_OLLAMA_HOSTS")
    addresses = socket.getaddrinfo(host, parsed.port or 80, type=socket.SOCK_STREAM)
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not (ip.is_loopback or host == "host.docker.internal"):
            raise ValueError("Ollama host must resolve to loopback or the configured container host")
    return endpoint.rstrip("/")


@dataclass(frozen=True)
class Generation:
    text: str
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None


def generate(model, system_prompt: str, user_prompt: str) -> Generation:
    endpoint = validate_ollama_endpoint(model.endpoint)
    started = time.perf_counter()
    payload = {
        "model": model.model_identifier,
        "stream": False,
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        "options": {"temperature": model.temperature, "num_predict": model.max_tokens},
    }
    with httpx.Client(timeout=model.timeout_seconds, follow_redirects=False, trust_env=False) as client:
        response = client.post(f"{endpoint}/api/chat", json=payload)
        response.raise_for_status()
        data = response.json()
    content = data.get("message", {}).get("content")
    if not isinstance(content, str):
        raise ValueError("Ollama response has no text content")
    if len(content) > 200_000:
        raise ValueError("Ollama response exceeds the output limit")
    return Generation(content, (time.perf_counter() - started) * 1000, data.get("prompt_eval_count"), data.get("eval_count"))


def test_connection(model) -> dict:
    if getattr(model, "provider", "ollama") == "replay":
        return {"ok": True, "model_available": True, "models_found": 0}
    endpoint = validate_ollama_endpoint(model.endpoint)
    with httpx.Client(timeout=min(model.timeout_seconds, 10), follow_redirects=False, trust_env=False) as client:
        response = client.get(f"{endpoint}/api/tags")
        response.raise_for_status()
        names = [item.get("name") for item in response.json().get("models", [])]
    return {"ok": model.model_identifier in names, "model_available": model.model_identifier in names, "models_found": len(names)}
