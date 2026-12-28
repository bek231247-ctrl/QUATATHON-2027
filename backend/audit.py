"""Demo roles (X-Demo-Role) and draft audit log store for TRACE Lite backend."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from backend.schemas import AuditEventOut, DemoRole

logger = logging.getLogger(__name__)

ALLOWED_ROLES: tuple[DemoRole, ...] = ("analyst", "lead", "auditor")
AUDIT_DISCLAIMER = (
    "Черновой журнал аудита демо-прототипа (без паролей/JWT). "
    "Предназначен для фиксации шагов разбора и экспорта аналитика."
)
MAX_AUDIT_EVENTS = 500


def resolve_demo_role(raw_header: str | None) -> DemoRole:
    """Resolve optional X-Demo-Role header (defaults to 'analyst')."""
    if raw_header is None or not raw_header.strip():
        return "analyst"
    candidate = raw_header.strip().lower()
    if candidate not in ALLOWED_ROLES:
        raise ValueError(
            f"Unsupported X-Demo-Role '{raw_header}'. Allowed: {', '.join(ALLOWED_ROLES)}."
        )
    return candidate  # type: ignore[return-value]


class AuditStore:
    """Bounded in-memory draft audit log with optional JSONL persistence."""

    def __init__(self, storage_path: Path | None = None, max_events: int = MAX_AUDIT_EVENTS) -> None:
        self._storage_path = storage_path
        self._max_events = max_events
        self._events: list[AuditEventOut] = []
        if storage_path is not None and storage_path.is_file():
            self._load(storage_path)

    def _load(self, path: Path) -> None:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                self._events.append(AuditEventOut.model_validate_json(line))
            if len(self._events) > self._max_events:
                self._events = self._events[-self._max_events :]
        except Exception as exc:
            logger.warning("Failed to load audit log from %s: %s", path, exc)
            self._events = []

    def _append_to_disk(self, event: AuditEventOut) -> None:
        if self._storage_path is None:
            return
        try:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            with self._storage_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event.model_dump(), ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.warning("Failed to append audit event to %s: %s", self._storage_path, exc)

    def record(
        self,
        *,
        role: DemoRole,
        action: str,
        subject_type: str | None = None,
        subject_id: str | None = None,
        job_id: str | None = None,
        status: str | None = None,
        details: str | None = None,
    ) -> AuditEventOut:
        event = AuditEventOut(
            event_id=f"aud_{uuid.uuid4().hex[:12]}",
            timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            role=role,
            action=action.strip(),
            subject_type=subject_type,
            subject_id=subject_id,
            job_id=job_id,
            status=status,
            details=details,
            is_draft_log=True,
        )
        self._events.append(event)
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events :]
        self._append_to_disk(event)
        return event

    def list_events(
        self,
        *,
        job_id: str | None = None,
        role: str | None = None,
        limit: int = 100,
    ) -> tuple[int, list[AuditEventOut]]:
        filtered = self._events
        if job_id is not None:
            filtered = [e for e in filtered if e.job_id == job_id]
        if role is not None:
            role_norm = role.strip().lower()
            filtered = [e for e in filtered if e.role == role_norm]
        total = len(filtered)
        # Newest first
        return total, list(reversed(filtered))[:limit]

    def clear(self) -> None:
        self._events.clear()
        if self._storage_path is not None and self._storage_path.is_file():
            try:
                self._storage_path.unlink()
            except OSError:
                pass
