"""The audit log: an append-only record of every change, written in the transaction that makes it.

Entries come from two places:

- log(): entries the services write themselves for the group tables, where one action means more
  than one row (a membership, a deletion and everything it clears, an owner change) and the
  entries link to each other through caused_by.
- The flush hook on AuditedSession: every row the ORM inserts, updates or deletes in any other
  table is recorded as row_created, metadata_changed or row_deleted. New routes and tables are
  covered without anyone remembering to call log().

Who acted comes from the request (AuditContext): the auth dependencies fill it in and
db.session_generator hands it to the session.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import event, insert, inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session

from userapp.core.models.enum import AuditActionEnum
from userapp.core.models.tables import AuditLog

# Tables the hook leaves alone: the log itself, the derived effective membership, and the group
# tables, whose changes the membership service logs explicitly
EXPLICIT_TABLES = {"audit_log", "group_effective_members", "groups", "group_members"}

# Bookkeeping columns that change on every write and say nothing about what was done
_SKIPPED_COLUMNS = {"created_at", "updated_at"}

# Columns whose value never goes in the log; the entry only says that it changed
_REDACTED_COLUMNS = {("tokens", "token")}
REDACTED = "<redacted>"

# Tables whose entries also fill group_id, so they show up on that group's history
_GROUP_COLUMNS = {"submit_nodes": "group_id"}

_SESSION_CONTEXT_KEY = "audit_context"
_SESSION_CAUSE_KEY = "audit_cause"


@dataclass
class AuditContext:
    """Who is behind the current request"""

    # The user the request runs as; in a "view as" session, the viewed user
    actor_id: int | None = None
    # In a "view as" session, the staff member really logged in
    impersonator_id: int | None = None
    # The API token the request authenticated with
    token_id: int | None = None

    def details(self) -> dict:
        extra = {}
        if self.impersonator_id is not None:
            extra["impersonator_id"] = self.impersonator_id
        if self.token_id is not None:
            extra["token_id"] = self.token_id
        return extra


def request_context(request) -> AuditContext:
    """The request's AuditContext, created on first use so the auth dependencies and the session
    share one object whichever runs first"""

    context = getattr(request.state, _SESSION_CONTEXT_KEY, None)
    if context is None:
        context = AuditContext()
        setattr(request.state, _SESSION_CONTEXT_KEY, context)
    return context


def bind_context(session: AsyncSession, context: AuditContext) -> None:
    session.info[_SESSION_CONTEXT_KEY] = context


def _context(session) -> AuditContext:
    return session.info.get(_SESSION_CONTEXT_KEY) or AuditContext()


def json_value(value):
    """JSONB has no datetime, enum or decimal"""

    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, dict):
        return {k: json_value(v) for k, v in value.items()}
    return value


async def log(
    session: AsyncSession,
    *,
    action: AuditActionEnum,
    actor_id: int | None,
    group_id: int | None = None,
    member_user_id: int | None = None,
    member_group_id: int | None = None,
    caused_by: int | None = None,
    details: dict | None = None,
    entity: str | None = None,
    entity_id: int | str | None = None,
) -> AuditLog:
    """Append an audit row in the caller's transaction. Flushes so .id can be used as caused_by
    on the entries this one triggers. Rows are never updated or deleted by the application.

    The entry is about the group unless entity says otherwise. The request's impersonator and API
    token, if any, are added to details."""

    if entity is None and group_id is not None:
        entity, entity_id = "groups", group_id
    extra = _context(session).details()
    if extra:
        details = {**(details or {}), **extra}

    entry = AuditLog(
        action=action,
        actor_id=actor_id,
        group_id=group_id,
        member_user_id=member_user_id,
        member_group_id=member_group_id,
        caused_by=caused_by,
        details=details,
        entity=entity,
        entity_id=None if entity_id is None else str(entity_id),
    )
    session.add(entry)
    await session.flush()
    return entry


async def log_many(session: AsyncSession, entries: list[dict]) -> None:
    """Append several audit rows in one statement. Each entry takes log()'s keyword arguments and
    is recorded as log() records it; nothing is returned, so no entry can be another's caused_by."""

    if not entries:
        return
    extra = _context(session).details()
    rows = []
    for entry in entries:
        group_id, entity, entity_id = entry.get("group_id"), entry.get("entity"), entry.get("entity_id")
        if entity is None and group_id is not None:
            entity, entity_id = "groups", group_id
        details = entry.get("details")
        if extra:
            details = {**(details or {}), **extra}
        rows.append({
            "action": entry["action"],
            "actor_id": entry.get("actor_id"),
            "group_id": group_id,
            "member_user_id": entry.get("member_user_id"),
            "member_group_id": entry.get("member_group_id"),
            "caused_by": entry.get("caused_by"),
            "details": details,
            "entity": entity,
            "entity_id": None if entity_id is None else str(entity_id),
        })
    await session.execute(insert(AuditLog.__table__), rows)


@contextmanager
def cause(session: AsyncSession, *, caused_by: int | None = None, reason: str | None = None):
    """Rows flushed inside the block are logged with this caused_by and details.reason. Flush
    before leaving the block: changes still pending afterwards are logged without them."""

    previous = session.info.get(_SESSION_CAUSE_KEY)
    session.info[_SESSION_CAUSE_KEY] = {"caused_by": caused_by, "reason": reason}
    try:
        yield
    finally:
        session.info[_SESSION_CAUSE_KEY] = previous


def _columns(mapper):
    """(attribute key, column name) for each column the log records"""

    return [
        (prop.key, prop.columns[0].name)
        for prop in mapper.column_attrs
        if prop.columns[0].name not in _SKIPPED_COLUMNS
    ]


def _recorded(table: str, column: str, value):
    return REDACTED if (table, column) in _REDACTED_COLUMNS else json_value(value)


def _entry(session: Session, obj, action: AuditActionEnum) -> dict | None:
    state = inspect(obj)
    mapper = state.mapper
    table = mapper.local_table.name
    if table in EXPLICIT_TABLES:
        return None

    if action == AuditActionEnum.metadata_changed:
        changes = {}
        for key, column in _columns(mapper):
            history = state.attrs[key].history
            if not history.has_changes():
                continue
            old = history.deleted[0] if history.deleted else None
            new = history.added[0] if history.added else None
            if old != new:
                changes[key] = {"old": _recorded(table, column, old), "new": _recorded(table, column, new)}
        if not changes:
            return None
        details = {"changes": changes}
    else:
        # A new row holds what the application set (server defaults are not loaded yet); a deleted
        # row holds what was loaded before the delete
        details = {"values": {
            key: _recorded(table, column, state.dict[key])
            for key, column in _columns(mapper) if key in state.dict
        }}

    primary_key = mapper.primary_key_from_instance(obj)
    entity_id = ",".join(str(part) for part in primary_key)

    context = _context(session)
    cause_info = session.info.get(_SESSION_CAUSE_KEY) or {}
    if cause_info.get("reason"):
        details["reason"] = cause_info["reason"]
    details.update(context.details())

    actor_id = context.actor_id
    member_user_id = None
    if table == "users":
        if action == AuditActionEnum.row_deleted:
            # The user is gone, so neither foreign key may point at them
            if actor_id == primary_key[0]:
                actor_id = None
        else:
            # Changes to a user's record show up on their own log
            member_user_id = primary_key[0]

    group_id = None
    if table in _GROUP_COLUMNS:
        group_id = getattr(obj, _GROUP_COLUMNS[table], None)

    return {
        "action": action,
        "actor_id": actor_id,
        "group_id": group_id,
        "member_user_id": member_user_id,
        "member_group_id": None,
        "caused_by": cause_info.get("caused_by"),
        "details": details,
        "entity": table,
        "entity_id": entity_id,
    }


def _after_flush(session: Session, flush_context) -> None:
    """Log every row of this flush. new, dirty and deleted still hold the pre-flush state here, and
    primary keys of new rows are assigned. The entries go in through the connection, so they do
    not start another flush."""

    entries = []
    for objects, action in (
        (session.new, AuditActionEnum.row_created),
        (session.dirty, AuditActionEnum.metadata_changed),
        (session.deleted, AuditActionEnum.row_deleted),
    ):
        for obj in objects:
            entry = _entry(session, obj, action)
            if entry is not None:
                entries.append(entry)
    if entries:
        session.connection().execute(insert(AuditLog.__table__), entries)


def _refuse_untracked_writes(orm_execute_state: ORMExecuteState) -> None:
    """A bulk UPDATE or DELETE never reaches the flush hook, so it would change rows without a
    trace. Load the rows and change them through the session instead."""

    if not (orm_execute_state.is_update or orm_execute_state.is_delete):
        return
    mapper = orm_execute_state.bind_mapper
    if mapper is not None and mapper.local_table.name not in EXPLICIT_TABLES:
        raise RuntimeError(
            f"Bulk {'UPDATE' if orm_execute_state.is_update else 'DELETE'} on {mapper.local_table.name} "
            "would bypass the audit log; change the rows through the session"
        )


class AuditedSession(Session):
    """The session the API runs on: every flush is recorded in the audit log"""


event.listen(AuditedSession, "after_flush", _after_flush)
event.listen(AuditedSession, "do_orm_execute", _refuse_untracked_writes)
