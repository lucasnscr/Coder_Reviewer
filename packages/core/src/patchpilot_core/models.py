from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

RunState = Literal[
    "queued",
    "planning",
    "implementing",
    "testing",
    "reviewing",
    "opening_pr",
    "completed",
    "failed",
    "cancelled",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ModelProfile(BaseModel):
    name: str
    base_url: str
    model_name: str
    api_key: str = ""
    temperature: float = 0.1
    max_tokens: int = 3200


class GitHubSettings(BaseModel):
    token: str = ""


class ModelSettings(BaseModel):
    coding_profiles: list[ModelProfile] = Field(default_factory=list)
    review_profile: ModelProfile | None = None


class AppSettings(BaseModel):
    github: GitHubSettings = Field(default_factory=GitHubSettings)
    models: ModelSettings = Field(default_factory=ModelSettings)


class CreateRunRequest(BaseModel):
    objective: str = Field(min_length=3)
    repo_url: str = Field(min_length=8)
    base_branch: str = "main"
    target_branch: str = ""
    provider_profile: str = "qwen-local"
    open_pr: bool = True


class ReviewFinding(BaseModel):
    title: str
    severity: Literal["low", "medium", "high", "critical"]
    summary: str
    file_path: str = ""
    line: int | None = None


class ReviewResult(BaseModel):
    decision: Literal["approved", "changes_requested", "blocked"]
    findings: list[ReviewFinding] = Field(default_factory=list)
    missing_tests: list[str] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    final_summary: str = ""


class ValidationResult(BaseModel):
    status: Literal["passed", "failed", "skipped"]
    commands: list[str] = Field(default_factory=list)
    output: str = ""


class CodingResult(BaseModel):
    summary: str
    commit_message: str
    changed_files: list[str] = Field(default_factory=list)
    raw_plan: dict = Field(default_factory=dict)


class WorkspaceContext(BaseModel):
    run_id: str
    repo_url: str
    repo_full_name: str
    base_branch: str
    branch_name: str
    local_path: str


class RunEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    run_id: str
    kind: str
    message: str
    payload: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class RunRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    objective: str
    repo_url: str
    state: RunState = "queued"
    base_branch: str = "main"
    target_branch: str = ""
    provider_profile: str = "qwen-local"
    open_pr: bool = True
    branch_name: str = ""
    pr_url: str = ""
    pr_number: int | None = None
    summary: str = ""
    diff_text: str = ""
    changed_files: list[str] = Field(default_factory=list)
    review: ReviewResult | None = None
    validation: ValidationResult | None = None
    error: str = ""
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
