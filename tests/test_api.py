from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient


def build_client(tmp_path: Path) -> TestClient:
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'patchpilot-test.db'}"
    os.environ["REDIS_URL"] = "memory://tests"
    from patchpilot_core.config import get_config

    get_config.cache_clear()
    from app.main import create_app

    return TestClient(create_app())


def test_create_run_and_list_runs(tmp_path: Path) -> None:
    client = build_client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "objective": "Add a changelog heading",
            "repo_url": "https://github.com/example/repo.git",
            "base_branch": "main",
            "target_branch": "feature/changelog",
            "provider_profile": "qwen-local",
            "open_pr": False,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["state"] == "queued"

    runs = client.get("/api/runs")
    assert runs.status_code == 200
    assert len(runs.json()) == 1

    events = client.get(f"/api/runs/{payload['id']}/events")
    assert events.status_code == 200
    assert events.json()[0]["kind"] == "queued"


def test_settings_roundtrip(tmp_path: Path) -> None:
    client = build_client(tmp_path)

    github = client.post("/api/settings/github", json={"token": "ghp_test"})
    assert github.status_code == 200
    assert github.json()["github"]["configured"] is True

    models = client.post(
        "/api/settings/models",
        json={
            "coding_profiles": [
                {
                    "name": "qwen-local",
                    "base_url": "http://localhost:11434/v1",
                    "model_name": "qwen2.5-coder:latest",
                    "api_key": "",
                    "temperature": 0.1,
                    "max_tokens": 3200,
                }
            ],
            "review_profile": {
                "name": "kimi-review",
                "base_url": "https://api.moonshot.ai/v1",
                "model_name": "kimi-k2",
                "api_key": "secret",
                "temperature": 0.1,
                "max_tokens": 3200,
            },
        },
    )
    assert models.status_code == 200
    assert models.json()["models"]["review_profile"]["name"] == "kimi-review"

    current = client.get("/api/settings")
    assert current.status_code == 200
    assert current.json()["github"]["configured"] is True
