from __future__ import annotations

from typing import Protocol

from .models import (
    AppSettings,
    CodingResult,
    CreateRunRequest,
    ReviewResult,
    RunEvent,
    RunRecord,
    ValidationResult,
    WorkspaceContext,
)


class RunStore(Protocol):
    def ensure_schema(self) -> None: ...
    def create_run(self, request: CreateRunRequest) -> RunRecord: ...
    def list_runs(self) -> list[RunRecord]: ...
    def get_run(self, run_id: str) -> RunRecord | None: ...
    def get_events(self, run_id: str) -> list[RunEvent]: ...
    def add_event(self, run_id: str, kind: str, message: str, payload: dict | None = None) -> RunEvent: ...
    def update_run(self, run_id: str, **fields: object) -> RunRecord: ...
    def load_settings(self) -> AppSettings: ...
    def save_github_settings(self, token: str) -> AppSettings: ...
    def save_model_settings(self, settings: AppSettings) -> AppSettings: ...


class QueueDispatcher(Protocol):
    def enqueue(self, run_id: str) -> None: ...
    def pop(self, timeout_seconds: int = 1) -> str | None: ...


class TaskSource(Protocol):
    def build_brief(self, run: RunRecord) -> str: ...


class ScmProvider(Protocol):
    def prepare_workspace(self, run: RunRecord, settings: AppSettings) -> WorkspaceContext: ...
    def collect_diff(self, workspace: WorkspaceContext) -> str: ...
    def finalize_run(
        self,
        workspace: WorkspaceContext,
        settings: AppSettings,
        commit_message: str,
        summary: str,
        open_pr: bool,
    ) -> dict: ...


class ExecutionProvider(Protocol):
    def implement(
        self,
        workspace: WorkspaceContext,
        settings: AppSettings,
        objective: str,
        provider_profile: str,
        max_context_chars: int,
    ) -> CodingResult: ...


class ValidationRunner(Protocol):
    def run(self, workspace: WorkspaceContext) -> ValidationResult: ...


class ReviewProvider(Protocol):
    def review(
        self,
        run: RunRecord,
        diff_text: str,
        validation: ValidationResult,
        coding_result: CodingResult,
        settings: AppSettings,
    ) -> ReviewResult: ...
