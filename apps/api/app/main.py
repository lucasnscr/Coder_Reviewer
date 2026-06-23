from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from patchpilot_core import AppSettings, CreateRunRequest, GitHubSettings, ModelSettings, RunService, get_config
from patchpilot_core.task_source import PromptTaskSource
from patchpilot_integrations import GitHubProvider, LocalValidationRunner, OpenAICompatibleCoderProvider, PostgresRunStore, RedisQueueDispatcher
from patchpilot_reviewer import GalileoStructuredReviewer


class GitHubSettingsRequest(BaseModel):
    token: str


def build_service() -> RunService:
    config = get_config()
    return RunService(
        config=config,
        store=PostgresRunStore(config.DATABASE_URL),
        queue=RedisQueueDispatcher(config.REDIS_URL),
        task_source=PromptTaskSource(),
        scm=GitHubProvider(),
        executor=OpenAICompatibleCoderProvider(),
        validator=LocalValidationRunner(),
        reviewer=GalileoStructuredReviewer(),
    )


def create_app() -> FastAPI:
    config = get_config()
    app = FastAPI(title="PatchPilot API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[config.WEB_ORIGIN, "http://localhost:4173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.service = build_service()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/runs")
    def list_runs():
        return app.state.service.list_runs()

    @app.post("/api/runs")
    def create_run(request: CreateRunRequest):
        return app.state.service.create_run(request)

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        run = app.state.service.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail={"error": "Run not found"})
        return run

    @app.get("/api/runs/{run_id}/events")
    def get_events(run_id: str):
        run = app.state.service.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail={"error": "Run not found"})
        return app.state.service.get_events(run_id)

    @app.post("/api/runs/{run_id}/cancel")
    def cancel_run(run_id: str):
        run = app.state.service.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail={"error": "Run not found"})
        return app.state.service.cancel_run(run_id)

    @app.post("/api/runs/{run_id}/retry")
    def retry_run(run_id: str):
        run = app.state.service.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail={"error": "Run not found"})
        return app.state.service.retry_run(run_id)

    @app.get("/api/settings")
    def get_settings():
        settings = app.state.service.store.load_settings()
        return {
            "github": {"configured": bool(settings.github.token)},
            "models": settings.models,
        }

    @app.post("/api/settings/github")
    def save_github_settings(request: GitHubSettingsRequest):
        settings = app.state.service.store.save_github_settings(request.token)
        return {
            "github": {"configured": bool(settings.github.token)},
            "models": settings.models,
        }

    @app.post("/api/settings/models")
    def save_model_settings(request: ModelSettings):
        current = app.state.service.store.load_settings()
        settings = AppSettings(github=current.github, models=request)
        saved = app.state.service.store.save_model_settings(settings)
        return {
            "github": {"configured": bool(saved.github.token)},
            "models": saved.models,
        }

    return app
