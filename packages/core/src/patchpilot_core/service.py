from __future__ import annotations

from typing import Any

from .config import AppConfig
from .graph import build_run_graph
from .interfaces import (
    ExecutionProvider,
    QueueDispatcher,
    ReviewProvider,
    RunStore,
    ScmProvider,
    TaskSource,
    ValidationRunner,
)
from .models import AppSettings, CodingResult, CreateRunRequest, ReviewResult, RunRecord, ValidationResult, WorkspaceContext


class RunProcessor:
    def __init__(
        self,
        *,
        config: AppConfig,
        store: RunStore,
        task_source: TaskSource,
        scm: ScmProvider,
        executor: ExecutionProvider,
        validator: ValidationRunner,
        reviewer: ReviewProvider,
    ) -> None:
        self.config = config
        self.store = store
        self.task_source = task_source
        self.scm = scm
        self.executor = executor
        self.validator = validator
        self.reviewer = reviewer
        self._workspace: WorkspaceContext | None = None
        self._settings: AppSettings | None = None
        self._run: RunRecord | None = None
        self._coding: CodingResult | None = None
        self._validation: ValidationResult | None = None
        self._review: ReviewResult | None = None

    def _load_run(self, run_id: str) -> RunRecord:
        run = self.store.get_run(run_id)
        if run is None:
            raise RuntimeError(f"Run not found: {run_id}")
        if run.state == "cancelled":
            raise RuntimeError(f"Run cancelled: {run_id}")
        self._run = run
        self._settings = self.store.load_settings()
        return run

    def _event(self, run_id: str, kind: str, message: str, payload: dict[str, Any] | None = None) -> None:
        self.store.add_event(run_id, kind, message, payload)

    def plan(self, state: dict[str, Any]) -> dict[str, Any]:
        run = self._load_run(state["run_id"])
        self.store.update_run(run.id, state="planning", error="")
        self._event(run.id, "planning", "Preparing local workspace and branch.")
        self._workspace = self.scm.prepare_workspace(run, self._settings or AppSettings())
        self.store.update_run(run.id, branch_name=self._workspace.branch_name)
        return {"run_id": run.id}

    def implement(self, state: dict[str, Any]) -> dict[str, Any]:
        run = self._load_run(state["run_id"])
        if self._workspace is None:
            raise RuntimeError("Workspace is not prepared.")
        self.store.update_run(run.id, state="implementing")
        self._event(run.id, "implementing", "Applying code changes from the objective.")
        brief = self.task_source.build_brief(run)
        self._coding = self.executor.implement(
            self._workspace,
            self._settings or AppSettings(),
            brief,
            run.provider_profile,
            self.config.EXECUTION_MAX_CONTEXT_CHARS,
        )
        self.store.update_run(
            run.id,
            summary=self._coding.summary,
            changed_files=self._coding.changed_files,
        )
        self._event(
            run.id,
            "implementation_complete",
            "Code changes were applied to the workspace.",
            {"changed_files": self._coding.changed_files},
        )
        return {"run_id": run.id}

    def test(self, state: dict[str, Any]) -> dict[str, Any]:
        run = self._load_run(state["run_id"])
        if self._workspace is None:
            raise RuntimeError("Workspace is not prepared.")
        self.store.update_run(run.id, state="testing")
        self._event(run.id, "testing", "Running validation heuristics.")
        self._validation = self.validator.run(self._workspace)
        self.store.update_run(run.id, validation=self._validation)
        self._event(
            run.id,
            "validation_complete",
            f"Validation finished with status '{self._validation.status}'.",
            {"commands": self._validation.commands},
        )
        return {"run_id": run.id}

    def review(self, state: dict[str, Any]) -> dict[str, Any]:
        run = self._load_run(state["run_id"])
        if self._workspace is None or self._coding is None or self._validation is None:
            raise RuntimeError("Review prerequisites are incomplete.")
        self.store.update_run(run.id, state="reviewing")
        self._event(run.id, "reviewing", "Running the structured reviewer.")
        diff_text = self.scm.collect_diff(self._workspace)
        self._review = self.reviewer.review(
            run,
            diff_text,
            self._validation,
            self._coding,
            self._settings or AppSettings(),
        )
        self.store.update_run(run.id, diff_text=diff_text, review=self._review)
        self._event(
            run.id,
            "review_complete",
            f"Reviewer decision: {self._review.decision}.",
            {"blocking_issues": self._review.blocking_issues},
        )
        return {
            "run_id": run.id,
            "approved": self._review.decision == "approved",
        }

    def review_gate(self, state: dict[str, Any]) -> str:
        return "approved" if state.get("approved") else "blocked"

    def open_pr(self, state: dict[str, Any]) -> dict[str, Any]:
        run = self._load_run(state["run_id"])
        if self._workspace is None or self._coding is None:
            raise RuntimeError("PR stage prerequisites are incomplete.")
        self.store.update_run(run.id, state="opening_pr")
        self._event(run.id, "opening_pr", "Committing changes and opening pull request when enabled.")
        result = self.scm.finalize_run(
            self._workspace,
            self._settings or AppSettings(),
            self._coding.commit_message,
            self._coding.summary,
            run.open_pr,
        )
        self.store.update_run(
            run.id,
            state="completed",
            pr_url=result.get("pr_url", ""),
            pr_number=result.get("pr_number"),
            updated_at=run.updated_at,
        )
        self._event(run.id, "completed", "Run completed successfully.", result)
        return {"run_id": run.id}

    def blocked(self, state: dict[str, Any]) -> dict[str, Any]:
        run = self._load_run(state["run_id"])
        blocking = self._review.blocking_issues if self._review else []
        error = "Reviewer blocked completion." if not blocking else "; ".join(blocking)
        self.store.update_run(run.id, state="failed", error=error)
        self._event(run.id, "failed", error)
        return {"run_id": run.id, "error": error}


class RunService:
    def __init__(
        self,
        *,
        config: AppConfig,
        store: RunStore,
        queue: QueueDispatcher,
        task_source: TaskSource,
        scm: ScmProvider,
        executor: ExecutionProvider,
        validator: ValidationRunner,
        reviewer: ReviewProvider,
    ) -> None:
        self.config = config
        self.store = store
        self.queue = queue
        self.task_source = task_source
        self.scm = scm
        self.executor = executor
        self.validator = validator
        self.reviewer = reviewer
        self.store.ensure_schema()

    def create_run(self, request: CreateRunRequest) -> RunRecord:
        run = self.store.create_run(request)
        self.store.add_event(run.id, "queued", "Run created and queued.")
        self.queue.enqueue(run.id)
        return run

    def list_runs(self) -> list[RunRecord]:
        return self.store.list_runs()

    def get_run(self, run_id: str) -> RunRecord | None:
        return self.store.get_run(run_id)

    def get_events(self, run_id: str):
        return self.store.get_events(run_id)

    def cancel_run(self, run_id: str) -> RunRecord:
        run = self.store.update_run(run_id, state="cancelled", error="Cancelled by operator.")
        self.store.add_event(run_id, "cancelled", "Run cancelled by operator.")
        return run

    def retry_run(self, run_id: str) -> RunRecord:
        run = self.store.update_run(
            run_id,
            state="queued",
            error="",
            pr_url="",
            pr_number=None,
            summary="",
            diff_text="",
            changed_files=[],
            review=None,
            validation=None,
        )
        self.store.add_event(run_id, "retried", "Run re-queued for another attempt.")
        self.queue.enqueue(run_id)
        return run

    def process_run(self, run_id: str) -> None:
        processor = RunProcessor(
            config=self.config,
            store=self.store,
            task_source=self.task_source,
            scm=self.scm,
            executor=self.executor,
            validator=self.validator,
            reviewer=self.reviewer,
        )
        graph = build_run_graph(processor)
        graph.invoke({"run_id": run_id})
