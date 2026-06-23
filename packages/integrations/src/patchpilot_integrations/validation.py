from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from patchpilot_core.models import ValidationResult, WorkspaceContext


class LocalValidationRunner:
    def run(self, workspace: WorkspaceContext) -> ValidationResult:
        local_path = Path(workspace.local_path)
        commands = self._detect_commands(local_path)
        if not commands:
            return ValidationResult(
                status="skipped",
                commands=[],
                output="No validation command was detected for this repository.",
            )

        outputs: list[str] = []
        status = "passed"
        for command in commands:
            proc = subprocess.run(
                command,
                cwd=local_path,
                shell=True,
                capture_output=True,
                text=True,
            )
            rendered = f"$ {command}\n{proc.stdout}\n{proc.stderr}".strip()
            outputs.append(rendered)
            if proc.returncode != 0:
                status = "failed"
                break

        return ValidationResult(
            status=status,
            commands=commands,
            output="\n\n".join(outputs),
        )

    @staticmethod
    def _detect_commands(local_path: Path) -> list[str]:
        commands: list[str] = []
        if (local_path / "tests").exists() and shutil.which("pytest"):
            commands.append("pytest -q")
            return commands

        package_json = local_path / "package.json"
        if package_json.exists() and shutil.which("npm"):
            try:
                payload = json.loads(package_json.read_text(encoding="utf-8"))
                scripts = payload.get("scripts") or {}
                if "test" in scripts:
                    commands.append("npm test")
            except json.JSONDecodeError:
                pass
        return commands
