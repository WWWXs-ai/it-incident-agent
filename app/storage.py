"""SQLite persistence for investigation reports and audit trails."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.audit import AuditEvent
from app.models import DiagnosisReport


class InvestigationNotFoundError(LookupError):
    pass


class IdempotencyConflictError(RuntimeError):
    pass


class InvestigationRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS investigations (
                    investigation_id TEXT PRIMARY KEY,
                    idempotency_key TEXT,
                    request_hash TEXT,
                    status TEXT NOT NULL,
                    service TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    audit_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_investigations_created_at "
                "ON investigations(created_at DESC)"
            )
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_investigations_idempotency_key "
                "ON investigations(idempotency_key) WHERE idempotency_key IS NOT NULL"
            )

    def save(
        self,
        report: DiagnosisReport,
        audit_events: list[AuditEvent],
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> None:
        report_json = report.model_dump_json()
        audit_json = json.dumps([event.model_dump(mode="json") for event in audit_events])
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO investigations (
                    investigation_id, idempotency_key, request_hash, status,
                    service, severity, created_at, report_json, audit_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.investigation_id,
                    idempotency_key,
                    request_hash,
                    report.status,
                    report.incident.service,
                    report.incident.severity.value,
                    report.created_at.isoformat(),
                    report_json,
                    audit_json,
                ),
            )

    def find_by_idempotency_key(self, key: str) -> tuple[DiagnosisReport, str | None] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT report_json, request_hash FROM investigations WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return DiagnosisReport.model_validate_json(row["report_json"]), row["request_hash"]

    def get(self, investigation_id: str) -> DiagnosisReport:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT report_json FROM investigations WHERE investigation_id = ?",
                (investigation_id,),
            ).fetchone()
        if row is None:
            raise InvestigationNotFoundError(investigation_id)
        return DiagnosisReport.model_validate_json(row["report_json"])

    def get_audit_events(self, investigation_id: str) -> list[AuditEvent]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT audit_json FROM investigations WHERE investigation_id = ?",
                (investigation_id,),
            ).fetchone()
        if row is None:
            raise InvestigationNotFoundError(investigation_id)
        return [AuditEvent.model_validate(item) for item in json.loads(row["audit_json"])]

    def list(self, limit: int = 50) -> list[DiagnosisReport]:
        safe_limit = max(1, min(limit, 100))
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT report_json FROM investigations ORDER BY created_at DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        return [DiagnosisReport.model_validate_json(row["report_json"]) for row in rows]

    def ping(self) -> bool:
        try:
            with self._connect() as connection:
                connection.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection
