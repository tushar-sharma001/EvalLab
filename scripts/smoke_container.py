"""Exercise the deployed proxy, sessions, CSRF and PostgreSQL path without a model."""

import http.cookiejar
import json
import urllib.request
from uuid import uuid4

BASE = "http://localhost:8080/api/v1"
cookies = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))


def request(path, method="GET", payload=None, csrf=None):
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    with opener.open(urllib.request.Request(BASE + path, data=body, headers=headers, method=method), timeout=10) as response:
        return json.load(response)


def main():
    email = f"ci-{uuid4()}@example.test"
    account = request("/auth/register", "POST", {"email": email, "password": "ci-testing-password-123"})
    assert account["user"]["email"] == email
    project = request("/projects", "POST", {"name": "Postgres smoke"}, account["csrf_token"])
    assert request(f"/projects/{project['id']}")["name"] == "Postgres smoke"
    assert len(request("/projects")["items"]) == 1
    print("Container API smoke passed")


if __name__ == "__main__":
    main()
