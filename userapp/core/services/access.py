"""Helpers shared by the access-object routes (submit nodes)"""
from datetime import datetime
from enum import Enum

from sqlalchemy.ext.asyncio import AsyncSession

from userapp.core.models.enum import AuditActionEnum
from userapp.core.services import audit


def actor_id(user_token) -> int | None:
    # API tokens and ALLOW_ADMIN_ACCESS have no user behind them, so those act as the system
    return user_token.user_id if user_token else None


def _json_value(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return value


async def apply_and_audit(
    session: AsyncSession,
    row,
    values: dict,
    *,
    entity: str,
    actor: int | None,
    group_id_after=lambda row: None,
) -> dict:
    """Set the given fields on row and write one metadata_changed entry for those that changed.
    Returns the changes (empty when nothing changed, in which case nothing is logged)."""

    changes = {}
    for field, new in values.items():
        old = getattr(row, field)
        if old != new:
            changes[field] = {"old": _json_value(old), "new": _json_value(new)}
            setattr(row, field, new)
    if changes:
        await session.flush()
        await audit.log(
            session,
            action=AuditActionEnum.metadata_changed,
            actor_id=actor,
            group_id=group_id_after(row),
            details={"entity": entity, "entity_id": row.id, "changes": changes},
        )
    return changes

