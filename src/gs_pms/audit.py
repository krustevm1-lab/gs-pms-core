"""Audit trail for manual/operator-initiated decisions.

Deliberately scoped to human-initiated actions taken through the API (create
a reservation, cancel one, resolve a KAMM/shared-queue item) - not routine
automated sync (iCal CREATE/UPDATE/NO_CHANGE), which would flood the log
with machine noise and dilute it for what it's actually for: catching
manual overrides. Entries are append-only; nothing here ever updates or
deletes a row.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.domain.enums import AuditAction
from gs_pms.domain.models import AuditLogEntry


def record_audit_event(
    session: Session,
    *,
    action: AuditAction,
    entity_type: str,
    entity_id: str,
    summary: str,
    before_state: str | None = None,
    after_state: str | None = None,
    actor: str | None = None,
) -> AuditLogEntry:
    entry = AuditLogEntry(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        before_state=before_state,
        after_state=after_state,
        actor=actor,
    )
    session.add(entry)
    session.flush()

    return entry


def list_recent_audit_entries(session: Session, *, limit: int = 200) -> list[AuditLogEntry]:
    # Ordered by id (insertion order), not created_at - see the id column's
    # docstring in domain/models.py for why wall-clock time isn't used here.
    stmt = select(AuditLogEntry).order_by(AuditLogEntry.id.desc()).limit(limit)

    return list(session.execute(stmt).scalars().all())
