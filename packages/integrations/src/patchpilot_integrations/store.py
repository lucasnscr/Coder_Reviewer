from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from patchpilot_core.models import (
    AppSettings,
    CreateRunRequest,
    ModelProfile,
    ModelSettings,
    ReviewResult,
    RunEvent,
    RunRecord,
    ValidationResult,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PostgresRunStore:
    """Run and settings storage backed by Postgres or SQLite."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._lock = threading.Lock()
        self._sqlite = database_url.startswith("sqlite:///")
        self._conn = self._connect()

    def _connect(self):
        if self._sqlite:
            db_path = self.database_url.replace("sqlite:///", "", 1)
            path = Path(db_path)
            if path.parent != Path("."):
                path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(db_path, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            return connection

        import psycopg

        return psycopg.connect(self.database_url, autocommit=True)

    def ensure_schema(self) -> None:
        statements = self._schema_sqlite() if self._sqlite else self._schema_postgres()
        for statement in statements:
            self._execute(statement)

    def create_run(self, request: CreateRunRequest) -> RunRecord:
        run = RunRecord(
            id=str(uuid4()),
            objective=request.objective,
            repo_url=request.repo_url,
            base_branch=request.base_branch,
            target_branch=request.target_branch,
            provider_profile=request.provider_profile,
            open_pr=request.open_pr,
        )
        self._execute(
            """
            INSERT INTO runs (
              id, objective, repo_url, state, base_branch, target_branch,
              provider_profile, open_pr, branch_name, pr_url, pr_number,
              summary, diff_text, changed_files_json, review_json, validation_json,
              error, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """ if self._sqlite else """
            INSERT INTO runs (
              id, objective, repo_url, state, base_branch, target_branch,
              provider_profile, open_pr, branch_name, pr_url, pr_number,
              summary, diff_text, changed_files_json, review_json, validation_json,
              error, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                run.id,
                run.objective,
                run.repo_url,
                run.state,
                run.base_branch,
                run.target_branch,
                run.provider_profile,
                int(run.open_pr),
                run.branch_name,
                run.pr_url,
                run.pr_number,
                run.summary,
                run.diff_text,
                json.dumps(run.changed_files),
                None,
                None,
                run.error,
                run.created_at.isoformat(),
                run.updated_at.isoformat(),
            ),
        )
        return run

    def list_runs(self) -> list[RunRecord]:
        rows = self._fetchall("SELECT * FROM runs ORDER BY created_at DESC")
        return [self._row_to_run(row) for row in rows]

    def get_run(self, run_id: str) -> RunRecord | None:
        row = self._fetchone("SELECT * FROM runs WHERE id = ?", (run_id,)) if self._sqlite else self._fetchone(
            "SELECT * FROM runs WHERE id = %s",
            (run_id,),
        )
        return self._row_to_run(row) if row else None

    def get_events(self, run_id: str) -> list[RunEvent]:
        rows = self._fetchall(
            "SELECT * FROM run_events WHERE run_id = ? ORDER BY created_at ASC" if self._sqlite
            else "SELECT * FROM run_events WHERE run_id = %s ORDER BY created_at ASC",
            (run_id,),
        )
        return [self._row_to_event(row) for row in rows]

    def add_event(self, run_id: str, kind: str, message: str, payload: dict | None = None) -> RunEvent:
        event = RunEvent(run_id=run_id, kind=kind, message=message, payload=payload or {})
        self._execute(
            "INSERT INTO run_events (id, run_id, kind, message, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?)"
            if self._sqlite else
            "INSERT INTO run_events (id, run_id, kind, message, payload_json, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                event.id,
                event.run_id,
                event.kind,
                event.message,
                json.dumps(event.payload),
                event.created_at.isoformat(),
            ),
        )
        return event

    def update_run(self, run_id: str, **fields: object) -> RunRecord:
        if not fields:
            run = self.get_run(run_id)
            if run is None:
                raise RuntimeError(f"Run not found: {run_id}")
            return run

        normalized: dict[str, object] = {}
        for key, value in fields.items():
            if key == "changed_files":
                normalized["changed_files_json"] = json.dumps(value or [])
            elif key == "review":
                normalized["review_json"] = None if value is None else value.model_dump_json()
            elif key == "validation":
                normalized["validation_json"] = None if value is None else value.model_dump_json()
            elif key == "updated_at":
                normalized["updated_at"] = value.isoformat() if hasattr(value, "isoformat") else str(value)
            elif key == "open_pr":
                normalized[key] = int(bool(value))
            else:
                normalized[key] = value

        normalized["updated_at"] = _utc_now()
        assignments = ", ".join(f"{key} = {'?' if self._sqlite else '%s'}" for key in normalized)
        params = tuple(normalized.values()) + (run_id,)
        query = f"UPDATE runs SET {assignments} WHERE id = {'?' if self._sqlite else '%s'}"
        self._execute(query, params)
        run = self.get_run(run_id)
        if run is None:
            raise RuntimeError(f"Run not found after update: {run_id}")
        return run

    def load_settings(self) -> AppSettings:
        row = self._fetchone("SELECT payload_json FROM app_settings WHERE key = ?" if self._sqlite else "SELECT payload_json FROM app_settings WHERE key = %s", ("app",))
        if not row:
            settings = AppSettings(
                models=ModelSettings(
                    coding_profiles=[
                        ModelProfile(
                            name="qwen-local",
                            base_url="http://localhost:11434/v1",
                            model_name="qwen2.5-coder:latest",
                        ),
                        ModelProfile(
                            name="kimi-remote",
                            base_url="https://api.moonshot.ai/v1",
                            model_name="kimi-k2",
                        ),
                    ],
                    review_profile=ModelProfile(
                        name="review-default",
                        base_url="http://localhost:11434/v1",
                        model_name="qwen2.5-coder:latest",
                    ),
                )
            )
            self._save_settings(settings)
            return settings
        return AppSettings.model_validate_json(row["payload_json"] if self._sqlite else row[0])

    def save_github_settings(self, token: str) -> AppSettings:
        settings = self.load_settings()
        settings.github.token = token
        self._save_settings(settings)
        return settings

    def save_model_settings(self, settings: AppSettings) -> AppSettings:
        self._save_settings(settings)
        return settings

    def _save_settings(self, settings: AppSettings) -> None:
        payload = settings.model_dump_json()
        if self._sqlite:
            self._execute(
                """
                INSERT INTO app_settings (key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET payload_json = excluded.payload_json, updated_at = excluded.updated_at
                """,
                ("app", payload, _utc_now()),
            )
            return

        self._execute(
            """
            INSERT INTO app_settings (key, payload_json, updated_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (key) DO UPDATE SET payload_json = EXCLUDED.payload_json, updated_at = EXCLUDED.updated_at
            """,
            ("app", payload, _utc_now()),
        )

    def _execute(self, query: str, params: tuple[Any, ...] = ()) -> None:
        with self._lock:
            cursor = self._conn.cursor()
            cursor.execute(query, params)
            cursor.close()
            if self._sqlite:
                self._conn.commit()

    def _fetchone(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        with self._lock:
            cursor = self._conn.cursor()
            cursor.execute(query, params)
            row = cursor.fetchone()
            cursor.close()
            return row

    def _fetchall(self, query: str, params: tuple[Any, ...] = ()) -> list[Any]:
        with self._lock:
            cursor = self._conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            cursor.close()
            return rows

    @staticmethod
    def _row_to_run(row: Any) -> RunRecord:
        review_json = row["review_json"] if isinstance(row, sqlite3.Row) else row[14]
        validation_json = row["validation_json"] if isinstance(row, sqlite3.Row) else row[15]
        changed_files_json = row["changed_files_json"] if isinstance(row, sqlite3.Row) else row[13]
        return RunRecord(
            id=row["id"] if isinstance(row, sqlite3.Row) else row[0],
            objective=row["objective"] if isinstance(row, sqlite3.Row) else row[1],
            repo_url=row["repo_url"] if isinstance(row, sqlite3.Row) else row[2],
            state=row["state"] if isinstance(row, sqlite3.Row) else row[3],
            base_branch=row["base_branch"] if isinstance(row, sqlite3.Row) else row[4],
            target_branch=row["target_branch"] if isinstance(row, sqlite3.Row) else row[5],
            provider_profile=row["provider_profile"] if isinstance(row, sqlite3.Row) else row[6],
            open_pr=bool(row["open_pr"] if isinstance(row, sqlite3.Row) else row[7]),
            branch_name=row["branch_name"] if isinstance(row, sqlite3.Row) else row[8],
            pr_url=row["pr_url"] if isinstance(row, sqlite3.Row) else row[9],
            pr_number=row["pr_number"] if isinstance(row, sqlite3.Row) else row[10],
            summary=row["summary"] if isinstance(row, sqlite3.Row) else row[11],
            diff_text=row["diff_text"] if isinstance(row, sqlite3.Row) else row[12],
            changed_files=json.loads(changed_files_json or "[]"),
            review=ReviewResult.model_validate_json(review_json) if review_json else None,
            validation=ValidationResult.model_validate_json(validation_json) if validation_json else None,
            error=row["error"] if isinstance(row, sqlite3.Row) else row[16],
            created_at=datetime.fromisoformat(row["created_at"] if isinstance(row, sqlite3.Row) else row[17]),
            updated_at=datetime.fromisoformat(row["updated_at"] if isinstance(row, sqlite3.Row) else row[18]),
        )

    @staticmethod
    def _row_to_event(row: Any) -> RunEvent:
        payload_json = row["payload_json"] if isinstance(row, sqlite3.Row) else row[4]
        return RunEvent(
            id=row["id"] if isinstance(row, sqlite3.Row) else row[0],
            run_id=row["run_id"] if isinstance(row, sqlite3.Row) else row[1],
            kind=row["kind"] if isinstance(row, sqlite3.Row) else row[2],
            message=row["message"] if isinstance(row, sqlite3.Row) else row[3],
            payload=json.loads(payload_json or "{}"),
            created_at=datetime.fromisoformat(row["created_at"] if isinstance(row, sqlite3.Row) else row[5]),
        )

    @staticmethod
    def _schema_sqlite() -> list[str]:
        return [
            """
            CREATE TABLE IF NOT EXISTS runs (
              id TEXT PRIMARY KEY,
              objective TEXT NOT NULL,
              repo_url TEXT NOT NULL,
              state TEXT NOT NULL,
              base_branch TEXT NOT NULL,
              target_branch TEXT NOT NULL,
              provider_profile TEXT NOT NULL,
              open_pr INTEGER NOT NULL,
              branch_name TEXT NOT NULL,
              pr_url TEXT NOT NULL,
              pr_number INTEGER,
              summary TEXT NOT NULL,
              diff_text TEXT NOT NULL,
              changed_files_json TEXT NOT NULL,
              review_json TEXT,
              validation_json TEXT,
              error TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS run_events (
              id TEXT PRIMARY KEY,
              run_id TEXT NOT NULL,
              kind TEXT NOT NULL,
              message TEXT NOT NULL,
              payload_json TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_settings (
              key TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
        ]

    @staticmethod
    def _schema_postgres() -> list[str]:
        return [
            """
            CREATE TABLE IF NOT EXISTS runs (
              id TEXT PRIMARY KEY,
              objective TEXT NOT NULL,
              repo_url TEXT NOT NULL,
              state TEXT NOT NULL,
              base_branch TEXT NOT NULL,
              target_branch TEXT NOT NULL,
              provider_profile TEXT NOT NULL,
              open_pr INTEGER NOT NULL,
              branch_name TEXT NOT NULL,
              pr_url TEXT NOT NULL,
              pr_number INTEGER,
              summary TEXT NOT NULL,
              diff_text TEXT NOT NULL,
              changed_files_json TEXT NOT NULL,
              review_json TEXT,
              validation_json TEXT,
              error TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS run_events (
              id TEXT PRIMARY KEY,
              run_id TEXT NOT NULL,
              kind TEXT NOT NULL,
              message TEXT NOT NULL,
              payload_json TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_settings (
              key TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """,
        ]
