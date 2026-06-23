from __future__ import annotations

import json
from pathlib import Path

from patchpilot_core.models import AppSettings, CodingResult, WorkspaceContext

from .openai_client import OpenAICompatibleClient


class OpenAICompatibleCoderProvider:
    def __init__(self) -> None:
        self.client = OpenAICompatibleClient()

    def implement(
        self,
        workspace: WorkspaceContext,
        settings: AppSettings,
        objective: str,
        provider_profile: str,
        max_context_chars: int,
    ) -> CodingResult:
        profile = next(
            (item for item in settings.models.coding_profiles if item.name == provider_profile),
            None,
        )
        if profile is None:
            raise RuntimeError(f"Unknown coding provider profile: {provider_profile}")

        local_path = Path(workspace.local_path)
        file_tree = self._collect_file_tree(local_path)
        prompt = (
            f"{objective}\n\n"
            "Repository file tree:\n"
            f"{file_tree[:max_context_chars]}\n\n"
            "Return JSON with keys: summary, commit_message, files.\n"
            "Each file item must contain path and content.\n"
            "Only include files that should exist after the change."
        )
        result = self.client.request_json(
            profile=profile,
            system_prompt=(
                "You are a coding agent producing direct repository edits. "
                "Prefer small, coherent changes. Return valid JSON only."
            ),
            user_prompt=prompt,
        )

        files = result.get("files") or []
        changed_files: list[str] = []
        for item in files:
            target = self._safe_path(local_path, item["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(item["content"], encoding="utf-8")
            changed_files.append(item["path"])

        summary = str(result.get("summary") or "Applied model-generated changes.")
        commit_message = str(result.get("commit_message") or "Apply PatchPilot changes")
        return CodingResult(
            summary=summary,
            commit_message=commit_message,
            changed_files=changed_files,
            raw_plan=result if isinstance(result, dict) else {"raw": json.dumps(result)},
        )

    @staticmethod
    def _collect_file_tree(root: Path) -> str:
        lines: list[str] = []
        for path in sorted(root.rglob("*")):
            if len(lines) >= 400:
                break
            if ".git" in path.parts or path.is_dir():
                continue
            try:
                rel = path.relative_to(root).as_posix()
            except ValueError:
                continue
            lines.append(rel)
        return "\n".join(lines)

    @staticmethod
    def _safe_path(root: Path, relative_path: str) -> Path:
        candidate = (root / relative_path).resolve()
        if root.resolve() not in candidate.parents and candidate != root.resolve():
            raise RuntimeError(f"Unsafe path returned by model: {relative_path}")
        return candidate
