from __future__ import annotations

from .models import RunRecord


class PromptTaskSource:
    """Build a normalized execution brief from a prompt-only input."""

    def build_brief(self, run: RunRecord) -> str:
        return (
            "You are implementing a software delivery objective in a Git repository.\n"
            f"Objective:\n{run.objective.strip()}\n\n"
            f"Repository: {run.repo_url}\n"
            f"Base branch: {run.base_branch}\n"
            f"Target branch: {run.target_branch or '(generate one)'}\n"
            "Return changes that are minimal, coherent, and reviewable."
        )
