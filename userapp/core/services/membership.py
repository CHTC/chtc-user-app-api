"""Group membership, ownership and lifecycle.

Every writer of group_members, groups.owner_group_id or group deletion goes through here so that
the cycle checks run under one lock and group_effective_members is kept in step in the same
transaction as the change: each edge added or removed inserts or deletes only the paths through
it. Routes never touch those tables directly.
"""
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select, text, func, insert, delete, any_, bindparam, Integer
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from userapp.core.models.enum import AuditActionEnum, EntityManagerEnum
from userapp.core.models.tables import Group, GroupMember, GroupEffectiveMember, User, SubmitNode, Project
from userapp.core.services import audit

# Taken by every membership/ownership writer (pg_advisory_xact_lock), so the cycle checks and
# the path updates below never interleave with another writer's.
EFFECTIVE_MEMBERSHIP_LOCK_KEY = 0x55534552

# One row per distinct path from a group down to a user. The path guard stops a cycle that
# slipped in (for example through a manual edit) from recursing forever; deleted groups are not
# roots, and have no memberships left to traverse. The full rewrite is the definition the
# incremental statements below must agree with (tests compare the two); the migration uses it to
# fill the table, and recompute_effective_membership repairs it.
RECOMPUTE_DELETE_SQL = "DELETE FROM group_effective_members"
RECOMPUTE_INSERT_SQL = """
    WITH RECURSIVE r(root_id, group_id, path) AS (
        SELECT g.id, g.id, ARRAY[g.id]
        FROM groups g
        WHERE g.deleted_at IS NULL
        UNION ALL
        SELECT r.root_id, gm.member_group_id, r.path || gm.member_group_id
        FROM r
        JOIN group_members gm ON gm.group_id = r.group_id
        WHERE gm.member_group_id IS NOT NULL
          AND NOT gm.member_group_id = ANY(r.path)
    )
    INSERT INTO group_effective_members (group_id, user_id, path)
    SELECT r.root_id, gm.member_user_id, r.path
    FROM r
    JOIN group_members gm ON gm.group_id = r.group_id
    WHERE gm.member_user_id IS NOT NULL
"""

# Every path that ends at :gid, as [root, ..., :gid], from each live root: :gid itself and every
# group that contains it. A user directly in :gid is reached through exactly these paths.
_PATHS_TO_GROUP_CTE = """
    up(id, path) AS (
        SELECT CAST(:gid AS integer), ARRAY[CAST(:gid AS integer)]
        UNION ALL
        SELECT gm.group_id, gm.group_id || up.path
        FROM up
        JOIN group_members gm ON gm.member_group_id = up.id
        WHERE NOT gm.group_id = ANY(up.path)
    )
"""

# User :uid joined group :gid: one row per path to :gid
_ADD_USER_EDGE_SQL = f"""
    WITH RECURSIVE {_PATHS_TO_GROUP_CTE}
    INSERT INTO group_effective_members (group_id, user_id, path)
    SELECT up.id, :uid, up.path
    FROM up
    JOIN groups g ON g.id = up.id AND g.deleted_at IS NULL
"""

# User :uid left group :gid: the rows whose path ends at :gid are the ones that went through that
# edge (a path ends at the group that holds the user directly)
_REMOVE_USER_EDGE_SQL = """
    DELETE FROM group_effective_members
    WHERE user_id = :uid AND path[cardinality(path)] = :gid
"""

# Users :uids joined group :gid: one row per path to :gid for each of them
_ADD_USERS_EDGE_SQL = f"""
    WITH RECURSIVE {_PATHS_TO_GROUP_CTE}
    INSERT INTO group_effective_members (group_id, user_id, path)
    SELECT up.id, u.id, up.path
    FROM up
    JOIN groups g ON g.id = up.id AND g.deleted_at IS NULL
    CROSS JOIN unnest(CAST(:uids AS integer[])) AS u(id)
"""

# Users :uids left group :gid
_REMOVE_USERS_EDGE_SQL = """
    DELETE FROM group_effective_members
    WHERE user_id = ANY(CAST(:uids AS integer[])) AND path[cardinality(path)] = :gid
"""

# Group :mid joined group :gid: every path to :gid followed by every path from :mid down to a
# group holding a user directly. The overlap guard keeps paths simple, as the full rewrite does.
_ADD_GROUP_EDGE_SQL = f"""
    WITH RECURSIVE {_PATHS_TO_GROUP_CTE},
    down(id, path) AS (
        SELECT CAST(:mid AS integer), ARRAY[CAST(:mid AS integer)]
        UNION ALL
        SELECT gm.member_group_id, down.path || gm.member_group_id
        FROM down
        JOIN group_members gm ON gm.group_id = down.id
        WHERE gm.member_group_id IS NOT NULL
          AND NOT gm.member_group_id = ANY(down.path)
    )
    INSERT INTO group_effective_members (group_id, user_id, path)
    SELECT up.id, gm.member_user_id, up.path || down.path
    FROM up
    JOIN groups g ON g.id = up.id AND g.deleted_at IS NULL
    CROSS JOIN down
    JOIN group_members gm ON gm.group_id = down.id AND gm.member_user_id IS NOT NULL
    WHERE NOT up.path && down.path
"""

# Group :mid left group :gid: the rows whose path steps from :gid straight to :mid. Paths are
# simple, so :gid appears in a path at most once.
_REMOVE_GROUP_EDGE_SQL = """
    DELETE FROM group_effective_members
    WHERE path @> ARRAY[CAST(:gid AS integer), CAST(:mid AS integer)]
      AND path[array_position(path, CAST(:gid AS integer)) + 1] = :mid
"""

# Group :gid was deleted: every row rooted at it or passing through it
_REMOVE_GROUP_SQL = """
    DELETE FROM group_effective_members
    WHERE path @> ARRAY[CAST(:gid AS integer)]
"""

# Groups reachable from :gid by following member_group edges downwards
_DESCENDANTS_SQL = """
    WITH RECURSIVE d(id, path) AS (
        SELECT gm.member_group_id, ARRAY[gm.member_group_id]
        FROM group_members gm
        WHERE gm.group_id = :gid AND gm.member_group_id IS NOT NULL
        UNION ALL
        SELECT gm.member_group_id, d.path || gm.member_group_id
        FROM d
        JOIN group_members gm ON gm.group_id = d.id
        WHERE gm.member_group_id IS NOT NULL
          AND NOT gm.member_group_id = ANY(d.path)
    )
    SELECT DISTINCT id FROM d WHERE id <> :gid
"""

# Groups that contain :gid, directly or transitively
_ANCESTORS_SQL = """
    WITH RECURSIVE a(id, path) AS (
        SELECT gm.group_id, ARRAY[gm.group_id]
        FROM group_members gm
        WHERE gm.member_group_id = :gid
        UNION ALL
        SELECT gm.group_id, a.path || gm.group_id
        FROM a
        JOIN group_members gm ON gm.member_group_id = a.id
        WHERE NOT gm.group_id = ANY(a.path)
    )
    SELECT DISTINCT id FROM a WHERE id <> :gid
"""


# Every path from an ancestor down to :gid, as [ancestor, ..., :gid]
_MEMBER_OF_PATHS_SQL = """
    WITH RECURSIVE a(id, path) AS (
        SELECT gm.group_id, ARRAY[gm.group_id, gm.member_group_id]
        FROM group_members gm
        WHERE gm.member_group_id = :gid
        UNION ALL
        SELECT gm.group_id, gm.group_id || a.path
        FROM a
        JOIN group_members gm ON gm.member_group_id = a.id
        WHERE NOT gm.group_id = ANY(a.path)
    )
    SELECT id, path FROM a ORDER BY id, cardinality(path), path
"""


# Every path from :gid down to a group below it, as [:gid, ..., descendant]
_MEMBER_GROUP_PATHS_SQL = """
    WITH RECURSIVE d(id, path) AS (
        SELECT gm.member_group_id, ARRAY[gm.group_id, gm.member_group_id]
        FROM group_members gm
        WHERE gm.group_id = :gid AND gm.member_group_id IS NOT NULL
        UNION ALL
        SELECT gm.member_group_id, d.path || gm.member_group_id
        FROM d
        JOIN group_members gm ON gm.group_id = d.id
        WHERE gm.member_group_id IS NOT NULL
          AND NOT gm.member_group_id = ANY(d.path)
    )
    SELECT id, path FROM d ORDER BY id, cardinality(path), path
"""


async def lock_membership(session: AsyncSession) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": EFFECTIVE_MEMBERSHIP_LOCK_KEY})


async def recompute_effective_membership(session: AsyncSession) -> None:
    """Rewrite all of group_effective_members from group_members. Callers hold the lock. Writers
    do not use this: they update only the paths through the edge they change (see add_member).
    It stays as the reference the incremental updates are tested against, and as a repair."""

    # Pending ORM changes have to be visible to the raw SQL below
    await session.flush()
    await session.execute(text(RECOMPUTE_DELETE_SQL))
    await session.execute(text(RECOMPUTE_INSERT_SQL))


async def descendant_group_ids(session: AsyncSession, group_id: int) -> set[int]:
    result = await session.execute(text(_DESCENDANTS_SQL), {"gid": group_id})
    return set(result.scalars())


async def ancestor_group_ids(session: AsyncSession, group_id: int) -> set[int]:
    result = await session.execute(text(_ANCESTORS_SQL), {"gid": group_id})
    return set(result.scalars())


async def member_of_paths(session: AsyncSession, group_id: int) -> dict[int, list[list[int]]]:
    """Groups that contain group_id mapped to every path through which they do, shortest first,
    each from the containing group down to group_id (the same orientation as effective paths)"""

    result = await session.execute(text(_MEMBER_OF_PATHS_SQL), {"gid": group_id})
    paths: dict[int, list[list[int]]] = {}
    for ancestor_id, path in result.all():
        paths.setdefault(ancestor_id, []).append(list(path))
    return paths


async def member_group_paths(session: AsyncSession, group_id: int) -> dict[int, list[list[int]]]:
    """Groups below group_id mapped to every path down to them, shortest first, each starting at group_id"""

    result = await session.execute(text(_MEMBER_GROUP_PATHS_SQL), {"gid": group_id})
    paths: dict[int, list[list[int]]] = {}
    for descendant_id, path in result.all():
        paths.setdefault(descendant_id, []).append(list(path))
    return paths


async def owner_chain(session: AsyncSession, group_id: int) -> list[int]:
    """[owner, owner's owner, ...], stopping at NULL or when an id repeats"""

    chain: list[int] = []
    seen = {group_id}
    current = group_id
    while True:
        owner_id = await session.scalar(select(Group.owner_group_id).where(Group.id == current))
        if owner_id is None or owner_id in seen:
            return chain
        chain.append(owner_id)
        seen.add(owner_id)
        current = owner_id


async def get_live_group(session: AsyncSession, group_id: int, label: str = "Group") -> Group:
    group = await session.scalar(select(Group).where(Group.id == group_id, Group.deleted_at.is_(None)))
    if group is None:
        raise HTTPException(status_code=404, detail=f"{label} {group_id} not found")
    return group


async def users_of_set(
    session: AsyncSession, group_ids: list[int], user_ids: list[int], direct: bool = False,
) -> set[int]:
    """The members of the groups together with the users: effective members, or with direct the
    users added to the groups themselves. 404 for a group that does not exist or is deleted, or a
    user that does not exist."""

    group_ids, user_ids = set(group_ids), set(user_ids)
    if group_ids:
        live = set((await session.execute(
            select(Group.id).where(Group.id.in_(group_ids), Group.deleted_at.is_(None))
        )).scalars())
        missing = sorted(group_ids - live)
        if missing:
            raise HTTPException(status_code=404, detail=f"Group {missing[0]} not found")
    if user_ids:
        found = set((await session.execute(select(User.id).where(User.id.in_(user_ids)))).scalars())
        missing = sorted(user_ids - found)
        if missing:
            raise HTTPException(status_code=404, detail=f"User {missing[0]} not found")

    members = set(user_ids)
    if group_ids and direct:
        members |= set((await session.execute(
            select(GroupMember.member_user_id).where(
                GroupMember.group_id.in_(group_ids), GroupMember.member_user_id.is_not(None),
            ).distinct()
        )).scalars())
    elif group_ids:
        members |= set((await session.execute(
            select(GroupEffectiveMember.user_id).where(GroupEffectiveMember.group_id.in_(group_ids)).distinct()
        )).scalars())
    return members


async def compare_user_sets(
    session: AsyncSession, left: tuple[list[int], list[int], bool], right: tuple[list[int], list[int], bool],
) -> dict[str, list]:
    """Splits the users of two sets, each given as (group_ids, user_ids, direct) as users_of_set
    takes them, into only_left, both and only_right, each ordered by name then id"""

    left_ids = await users_of_set(session, *left)
    right_ids = await users_of_set(session, *right)
    every = left_ids | right_ids
    # The lookup columns only; one array parameter, however many users
    users = (await session.execute(
        select(User.id, User.name, User.netid, User.email1)
        .where(User.id == any_(bindparam("ids", sorted(every), type_=ARRAY(Integer))))
        .order_by(User.name, User.id)
    )).mappings().all() if every else []
    return {
        "only_left": [user for user in users if user["id"] in left_ids and user["id"] not in right_ids],
        "both": [user for user in users if user["id"] in left_ids and user["id"] in right_ids],
        "only_right": [user for user in users if user["id"] not in left_ids],
    }


async def add_member(
    session: AsyncSession,
    *,
    group_id: int,
    actor_id: int | None,
    user_id: int | None = None,
    member_group_id: int | None = None,
    caused_by: int | None = None,
) -> GroupMember:
    """Adds one direct membership row, and the effective rows for the paths through it"""

    if (user_id is None) == (member_group_id is None):
        raise HTTPException(status_code=400, detail="Exactly one of user_id or group_id is required")

    await lock_membership(session)

    await get_live_group(session, group_id)
    if user_id is not None:
        if await session.scalar(select(User.id).where(User.id == user_id)) is None:
            raise HTTPException(status_code=404, detail=f"User {user_id} not found")
        existing = await session.scalar(
            select(GroupMember.id).where(GroupMember.group_id == group_id, GroupMember.member_user_id == user_id)
        )
    else:
        if member_group_id == group_id:
            raise HTTPException(status_code=400, detail="A group cannot be a member of itself")
        await get_live_group(session, member_group_id, label="Member group")
        # Adding G to H closes a loop exactly when H is already somewhere below G
        if group_id in await descendant_group_ids(session, member_group_id):
            raise HTTPException(status_code=400, detail="Adding this group would create a membership cycle")
        existing = await session.scalar(
            select(GroupMember.id).where(GroupMember.group_id == group_id, GroupMember.member_group_id == member_group_id)
        )

    if existing is not None:
        raise HTTPException(status_code=409, detail="Already a direct member of this group")

    member = GroupMember(
        group_id=group_id,
        member_user_id=user_id,
        member_group_id=member_group_id,
    )
    session.add(member)
    await session.flush()

    await audit.log(
        session,
        action=AuditActionEnum.member_added,
        actor_id=actor_id,
        group_id=group_id,
        member_user_id=user_id,
        member_group_id=member_group_id,
        caused_by=caused_by,
    )
    if user_id is not None:
        await session.execute(text(_ADD_USER_EDGE_SQL), {"gid": group_id, "uid": user_id})
    else:
        await session.execute(text(_ADD_GROUP_EDGE_SQL), {"gid": group_id, "mid": member_group_id})

    return member


async def load_member(session: AsyncSession, member: GroupMember) -> GroupMember:
    """The membership row with its server defaults and its member user and group loaded, for a
    route that returns it as GroupMemberGet. The member user's own relationships are not loaded."""

    return await session.scalar(
        select(GroupMember).where(GroupMember.id == member.id)
        .options(selectinload(GroupMember.member_user).noload("*"), selectinload(GroupMember.member_group))
        .execution_options(populate_existing=True)
    )


async def remove_member(
    session: AsyncSession,
    *,
    group_id: int,
    actor_id: int | None,
    user_id: int | None = None,
    member_group_id: int | None = None,
    caused_by: int | None = None,
) -> None:
    """Deletes one direct membership row, and the effective rows for the paths through it.
    Effective membership gained through other paths stays."""

    if (user_id is None) == (member_group_id is None):
        raise HTTPException(status_code=400, detail="Exactly one of user_id or group_id is required")

    await lock_membership(session)

    stmt = select(GroupMember).where(GroupMember.group_id == group_id)
    if user_id is not None:
        stmt = stmt.where(GroupMember.member_user_id == user_id)
    else:
        stmt = stmt.where(GroupMember.member_group_id == member_group_id)
    member = await session.scalar(stmt)
    if member is None:
        raise HTTPException(status_code=404, detail="Not a direct member of this group")

    await session.delete(member)
    await session.flush()

    await audit.log(
        session,
        action=AuditActionEnum.member_removed,
        actor_id=actor_id,
        group_id=group_id,
        member_user_id=user_id,
        member_group_id=member_group_id,
        caused_by=caused_by,
    )
    if user_id is not None:
        await session.execute(text(_REMOVE_USER_EDGE_SQL), {"gid": group_id, "uid": user_id})
    else:
        await session.execute(text(_REMOVE_GROUP_EDGE_SQL), {"gid": group_id, "mid": member_group_id})


async def add_users(
    session: AsyncSession,
    *,
    group_id: int,
    user_ids,
    actor_id: int | None,
    caused_by: int | None = None,
) -> None:
    """Adds users as direct members of a group in a fixed number of statements, whatever their
    number: the membership rows, one audit entry per user as add_member writes it, and the
    effective rows for every path through the new edges. 404 for a missing group or user, 409 if
    any of them is already a direct member."""

    user_ids = list(dict.fromkeys(user_ids))
    if not user_ids:
        return
    await lock_membership(session)
    await get_live_group(session, group_id)

    found = set((await session.execute(select(User.id).where(User.id.in_(user_ids)))).scalars())
    missing = [user_id for user_id in user_ids if user_id not in found]
    if missing:
        raise HTTPException(status_code=404, detail=f"User {missing[0]} not found")
    existing = await session.scalar(
        select(GroupMember.member_user_id).where(
            GroupMember.group_id == group_id, GroupMember.member_user_id.in_(user_ids),
        ).limit(1)
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"User {existing} is already a direct member of this group")

    # Pending ORM changes have to be visible to the statements below
    await session.flush()
    await session.execute(
        insert(GroupMember.__table__),
        [{"group_id": group_id, "member_user_id": user_id} for user_id in user_ids],
    )
    await audit.log_many(session, [
        {"action": AuditActionEnum.member_added, "actor_id": actor_id, "group_id": group_id,
         "member_user_id": user_id, "caused_by": caused_by}
        for user_id in user_ids
    ])
    await session.execute(text(_ADD_USERS_EDGE_SQL), {"gid": group_id, "uids": user_ids})


async def remove_users(
    session: AsyncSession,
    *,
    group_id: int,
    user_ids,
    actor_id: int | None,
    caused_by: int | None = None,
) -> None:
    """Removes users' direct memberships of a group in a fixed number of statements, whatever their
    number, with an audit entry per user as remove_member writes it. Effective membership gained
    through other paths stays. 404 if any of them is not a direct member."""

    user_ids = list(dict.fromkeys(user_ids))
    if not user_ids:
        return
    await lock_membership(session)

    await session.flush()
    removed = set((await session.execute(
        delete(GroupMember.__table__).where(
            GroupMember.__table__.c.group_id == group_id,
            GroupMember.__table__.c.member_user_id.in_(user_ids),
        ).returning(GroupMember.__table__.c.member_user_id)
    )).scalars())
    missing = [user_id for user_id in user_ids if user_id not in removed]
    if missing:
        raise HTTPException(status_code=404, detail=f"User {missing[0]} is not a direct member of this group")

    await audit.log_many(session, [
        {"action": AuditActionEnum.member_removed, "actor_id": actor_id, "group_id": group_id,
         "member_user_id": user_id, "caused_by": caused_by}
        for user_id in user_ids
    ])
    await session.execute(text(_REMOVE_USERS_EDGE_SQL), {"gid": group_id, "uids": user_ids})


async def remove_user_from_group_tree(
    session: AsyncSession,
    *,
    group_id: int,
    user_id: int,
    actor_id: int | None,
    is_staff: bool,
) -> list[Group]:
    """Removes the user's direct membership of the group and of every group below it, at any depth,
    that the caller administers (staff administer all of them). Returns the groups the user was
    removed from. Memberships in groups the caller does not administer stay."""

    await lock_membership(session)
    await get_live_group(session, group_id)

    tree = {group_id} | await descendant_group_ids(session, group_id)
    rows = (await session.execute(
        select(Group).join(GroupMember, GroupMember.group_id == Group.id).where(
            GroupMember.member_user_id == user_id,
            GroupMember.group_id.in_(tree),
            Group.deleted_at.is_(None),
        ).order_by(Group.display_name, Group.id)
    )).scalars().all()
    if not rows:
        raise HTTPException(status_code=404, detail="User is not a direct member of this group or any group in it")

    removable = [group for group in rows if is_staff or await is_group_administrator(session, actor_id, group.id)]
    if not removable:
        raise HTTPException(
            status_code=403,
            detail="User is only a direct member of groups you do not administer: "
                   + ", ".join(group.display_name for group in rows),
        )

    for group in removable:
        await remove_member(session, group_id=group.id, actor_id=actor_id, user_id=user_id)
    return removable


async def set_owner_group(
    session: AsyncSession,
    *,
    group_id: int,
    owner_group_id: int | None,
    actor_id: int | None,
) -> Group:
    """Only staff call this. Ownership is not part of effective membership, so no recompute."""

    await lock_membership(session)

    group = await get_live_group(session, group_id)

    if owner_group_id is not None:
        if owner_group_id == group_id:
            raise HTTPException(status_code=400, detail="A group cannot own itself")
        await get_live_group(session, owner_group_id, label="Owner group")
        # If this group already sits somewhere above the new owner, the new owner would end up
        # owning the group that owns it
        if group_id in await owner_chain(session, owner_group_id):
            raise HTTPException(status_code=400, detail="Setting this owner group would create an ownership loop")

    old_owner_id = group.owner_group_id
    if old_owner_id == owner_group_id:
        return group

    group.owner_group_id = owner_group_id
    await session.flush()

    await audit.log(
        session,
        action=AuditActionEnum.owner_group_changed,
        actor_id=actor_id,
        group_id=group_id,
        member_group_id=owner_group_id,
        details={"old": old_owner_id, "new": owner_group_id},
    )
    await session.refresh(group)
    return group


async def _insert_group(
    session: AsyncSession,
    *,
    display_name: str,
    owner_group_id: int | None,
    unix_name: str | None = None,
    unix_gid: int | None = None,
    description: str | None = None,
    managed_by: EntityManagerEnum = EntityManagerEnum.APPLICATION,
) -> Group:
    group = Group(
        display_name=display_name,
        unix_name=unix_name,
        owner_group_id=owner_group_id,
        unix_gid=unix_gid,
        description=description,
        managed_by=managed_by,
    )
    session.add(group)
    await session.flush()
    return group


async def create_group(
    session: AsyncSession,
    *,
    actor_id: int | None,
    display_name: str,
    unix_name: str | None = None,
    unix_gid: int | None = None,
    description: str | None = None,
    managed_by: EntityManagerEnum = EntityManagerEnum.APPLICATION,
    owner_group_id: int | None = None,
    administration: Literal["none", "owners", "owners_and_managers"] = "none",
    created_for: dict | None = None,
) -> Group:
    """Creates a group, and with administration != "none" the administrator groups that own it:

        owners:               O (owned by staff) owns B
        owners_and_managers:  O (owned by staff) owns M, O is a member of M, M owns B

    O and M are labelled "<display_name> Owners" / "<display_name> Managers" and are not unix groups.
    """

    if administration not in ("none", "owners", "owners_and_managers"):
        raise HTTPException(status_code=400, detail=f"Unknown administration {administration!r}")
    if administration != "none" and owner_group_id is not None:
        raise HTTPException(status_code=400, detail="owner_group_id cannot be combined with administration")
    if unix_gid is not None and unix_name is None:
        raise HTTPException(status_code=400, detail="A group with a unix_gid needs a unix_name")

    await lock_membership(session)

    if owner_group_id is not None:
        await get_live_group(session, owner_group_id, label="Owner group")

    owners_group = managers_group = None
    if administration != "none":
        owners_group = await _insert_group(session, display_name=f"{display_name} Owners", owner_group_id=None)
        if administration == "owners_and_managers":
            managers_group = await _insert_group(
                session, display_name=f"{display_name} Managers", owner_group_id=owners_group.id,
            )
        owner_group_id = (managers_group or owners_group).id

    group = await _insert_group(
        session, display_name=display_name, unix_name=unix_name, owner_group_id=owner_group_id,
        unix_gid=unix_gid, description=description, managed_by=managed_by,
    )

    details = {"display_name": group.display_name, "unix_name": group.unix_name, "owner_group_id": group.owner_group_id}
    if created_for is not None:
        details["created_for"] = created_for
    created = await audit.log(
        session, action=AuditActionEnum.group_created, actor_id=actor_id, group_id=group.id, details=details,
    )

    # The administrator groups' entries point back at the entry for the group they were made for
    for admin_group, role in ((owners_group, "owners"), (managers_group, "managers")):
        if admin_group is None:
            continue
        await audit.log(
            session,
            action=AuditActionEnum.group_created,
            actor_id=actor_id,
            group_id=admin_group.id,
            caused_by=created.id,
            details={
                "display_name": admin_group.display_name,
                "owner_group_id": admin_group.owner_group_id,
                "created_for": {"entity": "group", "entity_id": group.id, "role": role},
            },
        )

    if managers_group is not None:
        # Owners edit the base group as well because they are members of the managers group;
        # owning the managers group alone would not be enough
        await add_member(
            session, group_id=managers_group.id, actor_id=actor_id,
            member_group_id=owners_group.id, caused_by=created.id,
        )

    # created_at / updated_at are server defaults and must be loaded before the route serializes it
    await session.refresh(group)
    return group


async def create_project_groups(
    session: AsyncSession,
    *,
    actor_id: int | None,
    project: Project,
) -> tuple[Group, Group, Group]:
    """Creates (pi_group, managers_group, project_group) for a project and points the project at
    them. pi has no owner and is a member of managers and of the project group; managers owns
    nothing but the project group, and the pi group owns managers (the design's Project section).
    They are labelled "<project name> PIs" / "Managers" / "Members" and are not unix groups."""

    await lock_membership(session)

    async def new_group(label: str, owner_group_id: int | None, role: str) -> Group:
        group = await _insert_group(session, display_name=f"{project.name} {label}", owner_group_id=owner_group_id)
        await audit.log(
            session,
            action=AuditActionEnum.group_created,
            actor_id=actor_id,
            group_id=group.id,
            details={
                "display_name": group.display_name,
                "owner_group_id": owner_group_id,
                "created_for": {"entity": "project", "entity_id": project.id, "role": role},
            },
        )
        return group

    pi_group = await new_group("PIs", None, "pi")
    managers_group = await new_group("Managers", pi_group.id, "managers")
    project_group = await new_group("Members", managers_group.id, "project")

    await add_member(session, group_id=managers_group.id, actor_id=actor_id, member_group_id=pi_group.id)
    await add_member(session, group_id=project_group.id, actor_id=actor_id, member_group_id=pi_group.id)

    project.pi_group_id = pi_group.id
    project.project_group_id = project_group.id
    await session.flush()

    return pi_group, managers_group, project_group


async def delete_group(session: AsyncSession, *, group_id: int, actor_id: int | None) -> None:
    """Soft delete. The unix_name and unix_gid stay on the row so they are never reused."""

    await lock_membership(session)

    group = await get_live_group(session, group_id)
    # Read before the flush expires the row's attributes
    names = {"display_name": group.display_name, "unix_name": group.unix_name}
    group.deleted_at = func.now()
    await session.flush()

    deleted = await audit.log(
        session, action=AuditActionEnum.group_deleted, actor_id=actor_id, group_id=group_id, details=names,
    )

    # Memberships in both directions, the group's own members and its membership in other groups,
    # deleted in one statement and logged in another
    members = GroupMember.__table__
    removed = (await session.execute(
        delete(members).where((members.c.group_id == group_id) | (members.c.member_group_id == group_id))
        .returning(members.c.group_id, members.c.member_user_id, members.c.member_group_id)
    )).all()
    await audit.log_many(session, [
        {"action": AuditActionEnum.member_removed, "actor_id": actor_id, "group_id": row.group_id,
         "member_user_id": row.member_user_id, "member_group_id": row.member_group_id,
         "caused_by": deleted.id, "details": {"reason": "group_deleted"}}
        for row in removed
    ])

    # Groups this one owned become staff-only
    owned = (await session.execute(select(Group).where(Group.owner_group_id == group_id))).scalars().all()
    for owned_group in owned:
        owned_group.owner_group_id = None
    await audit.log_many(session, [
        {"action": AuditActionEnum.owner_group_changed, "actor_id": actor_id, "group_id": owned_group.id,
         "member_group_id": group_id, "caused_by": deleted.id,
         "details": {"old": group_id, "new": None, "reason": "group_deleted"}}
        for owned_group in owned
    ])

    # Access entries that pointed at the group keep existing but grant access to no one. The audit
    # hook logs each cleared reference, linked to the deletion.
    references = (
        (SubmitNode, SubmitNode.group_id, "group_id"),
        (Project, Project.pi_group_id, "pi_group_id"),
        (Project, Project.project_group_id, "project_group_id"),
    )
    with audit.cause(session, caused_by=deleted.id, reason="group_deleted"):
        for model, column, field in references:
            rows = (await session.execute(select(model).where(column == group_id))).scalars().all()
            for row in rows:
                setattr(row, field, None)
        await session.flush()

    # Every path that used one of the removed memberships, or started at the group, passes through it
    await session.execute(text(_REMOVE_GROUP_SQL), {"gid": group_id})


UNIX_GID_LOCK_KEY = 0x55534547  # serializes allocations so two groups never pick the same free gid
UNIX_GID_RANGE = (40000, 60000)

# The rule the old trg_assign_lowest_unix_gid insert trigger used: the lowest gid in range that
# no group holds and no user has as a uid
_NEXT_FREE_GID_SQL = """
    SELECT gid FROM (
        SELECT generate_series(CAST(:low AS integer), CAST(:high AS integer)) AS gid
        EXCEPT SELECT unix_gid FROM groups WHERE unix_gid IS NOT NULL
        EXCEPT SELECT unix_uid FROM users WHERE unix_uid IS NOT NULL
    ) AS available
    ORDER BY gid
    LIMIT 1
"""


async def allocate_unix_gid(session: AsyncSession, *, group_id: int, actor_id: int | None) -> Group:
    """Gives a group without a unix_gid the lowest free one. Staff call this for groups that
    should be unix groups; new groups no longer get one automatically."""

    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": UNIX_GID_LOCK_KEY})

    group = await get_live_group(session, group_id)
    if group.unix_gid is not None:
        raise HTTPException(status_code=409, detail=f"Group already has unix_gid {group.unix_gid}")
    if group.unix_name is None:
        raise HTTPException(status_code=409, detail="Give the group a unix_name before a unix_gid")

    low, high = UNIX_GID_RANGE
    gid = await session.scalar(text(_NEXT_FREE_GID_SQL), {"low": low, "high": high})
    if gid is None:
        raise HTTPException(status_code=409, detail=f"No available unix_gid in range {low}-{high}")

    group.unix_gid = gid
    await session.flush()
    await audit.log(
        session,
        action=AuditActionEnum.metadata_changed,
        actor_id=actor_id,
        group_id=group_id,
        details={"changes": {"unix_gid": {"old": None, "new": gid}}, "reason": "allocated"},
    )
    await session.refresh(group)
    return group


async def is_group_administrator(session: AsyncSession, user_id: int, group_id: int) -> bool:
    """The rule for every group: effective member of its owner_group. Staff are checked by callers."""

    owner_group_id = await session.scalar(select(Group.owner_group_id).where(Group.id == group_id))
    if owner_group_id is None:
        return False
    result = await session.scalar(
        text("SELECT 1 FROM group_effective_members WHERE group_id = :g AND user_id = :u LIMIT 1"),
        {"g": owner_group_id, "u": user_id},
    )
    return result is not None


async def administers_any_group(session: AsyncSession, user_id: int) -> bool:
    """Whether the user is an effective member of some live group's owner group: a PI (the pi
    group owns the managers group) or any other group owner. They get to look users and groups
    up so they can add them."""

    found = await session.scalar(
        select(Group.id).where(
            Group.deleted_at.is_(None),
            Group.owner_group_id.in_(
                select(GroupEffectiveMember.group_id).where(GroupEffectiveMember.user_id == user_id)
            ),
        ).limit(1)
    )
    return found is not None


def managed_projects_clause(user_id: int):
    """WHERE clause for the projects the user manages: an effective member of the group that owns
    the project group (the managers group, which holds the pi group by default)"""

    return Project.project_group_id.in_(
        select(Group.id).where(
            Group.deleted_at.is_(None),
            Group.owner_group_id.in_(
                select(GroupEffectiveMember.group_id).where(GroupEffectiveMember.user_id == user_id)
            ),
        )
    )


async def manages_any_project(session: AsyncSession, user_id: int) -> bool:
    return await session.scalar(select(Project.id).where(managed_projects_clause(user_id)).limit(1)) is not None


async def administrable_group_ids(session: AsyncSession, user_id: int) -> set[int]:
    """Live groups the user administers; deleted ones do not count, as in administers_any_group"""

    result = await session.execute(
        select(Group.id).where(
            Group.deleted_at.is_(None),
            Group.owner_group_id.in_(
                select(GroupEffectiveMember.group_id).where(GroupEffectiveMember.user_id == user_id)
            )
        )
    )
    return set(result.scalars())
