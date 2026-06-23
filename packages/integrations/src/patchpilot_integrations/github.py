from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import httpx

from patchpilot_core.config import get_config
from patchpilot_core.models import AppSettings, RunRecord, WorkspaceContext


class GitHubProvider:
    def __init__(self) -> None:
        self.config = get_config()

    def prepare_workspace(self, run: RunRecord, settings: AppSettings) -> WorkspaceContext:
        repo_full_name = self._parse_repo(run.repo_url)
        local_path = self.config.workspace_root / run.id
        if local_path.exists():
            shutil.rmtree(local_path)

        clone_url = self._clone_url(run.repo_url, settings.github.token)
        clone_cmd = ["git", "clone", "--depth", "1"]
        if run.base_branch:
            clone_cmd.extend(["--branch", run.base_branch])
        clone_cmd.extend([clone_url, str(local_path)])
        subprocess.run(clone_cmd, check=True, capture_output=True, text=True)

        branch_name = run.target_branch or self._generate_branch_name(run.objective, run.id)
        subprocess.run(
            ["git", "checkout", "-b", branch_name],
            cwd=local_path,
            check=True,
            capture_output=True,
            text=True,
        )
        return WorkspaceContext(
            run_id=run.id,
            repo_url=run.repo_url,
            repo_full_name=repo_full_name,
            base_branch=run.base_branch,
            branch_name=branch_name,
            local_path=str(local_path),
        )

    def collect_diff(self, workspace: WorkspaceContext) -> str:
        result = subprocess.run(
            ["git", "diff", "--", "."],
            cwd=workspace.local_path,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout

    def finalize_run(
        self,
        workspace: WorkspaceContext,
        settings: AppSettings,
        commit_message: str,
        summary: str,
        open_pr: bool,
    ) -> dict:
        env = os.environ.copy()
        env["GIT_AUTHOR_NAME"] = self.config.GIT_AUTHOR_NAME
        env["GIT_AUTHOR_EMAIL"] = self.config.GIT_AUTHOR_EMAIL
        env["GIT_COMMITTER_NAME"] = self.config.GIT_AUTHOR_NAME
        env["GIT_COMMITTER_EMAIL"] = self.config.GIT_AUTHOR_EMAIL

        subprocess.run(["git", "add", "-A"], cwd=workspace.local_path, check=True, env=env)
        status = subprocess.run(
            ["git", "status", "--short"],
            cwd=workspace.local_path,
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        if not status.stdout.strip():
            return {"message": "No changes to commit."}

        subprocess.run(
            ["git", "commit", "-m", commit_message],
            cwd=workspace.local_path,
            check=True,
            env=env,
            capture_output=True,
            text=True,
        )

        head_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=workspace.local_path,
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout.strip()

        payload = {"commit_sha": head_sha, "branch_name": workspace.branch_name}
        if not open_pr or not settings.github.token:
            payload["message"] = "Run completed without remote PR publication."
            return payload

        subprocess.run(
            ["git", "push", "-u", "origin", workspace.branch_name],
            cwd=workspace.local_path,
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        pr_data = self._open_pull_request(
            repo_full_name=workspace.repo_full_name,
            token=settings.github.token,
            title=commit_message,
            body=summary,
            head=workspace.branch_name,
            base=workspace.base_branch,
        )
        payload["pr_url"] = pr_data.get("html_url", "")
        payload["pr_number"] = pr_data.get("number")
        return payload

    @staticmethod
    def _parse_repo(repo_url: str) -> str:
        match = re.search(r"github\.com[:/](.+?)(?:\.git)?$", repo_url)
        if not match:
            raise RuntimeError(f"Unsupported repository URL: {repo_url}")
        return match.group(1)

    @staticmethod
    def _clone_url(repo_url: str, token: str) -> str:
        if not token or "github.com" not in repo_url:
            return repo_url
        normalized = repo_url.replace("https://", "")
        normalized = normalized.removeprefix("git@").replace("github.com:", "github.com/")
        return f"https://x-access-token:{token}@{normalized}"

    @staticmethod
    def _generate_branch_name(objective: str, run_id: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", objective.lower()).strip("-")[:40] or "run"
        return f"patchpilot/{slug}-{run_id[:8]}"

    @staticmethod
    def _open_pull_request(
        *,
        repo_full_name: str,
        token: str,
        title: str,
        body: str,
        head: str,
        base: str,
    ) -> dict:
        response = httpx.post(
            f"https://api.github.com/repos/{repo_full_name}/pulls",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            json={
                "title": title,
                "body": body,
                "head": head,
                "base": base,
            },
            timeout=60,
        )
        response.raise_for_status()
        return response.json()
