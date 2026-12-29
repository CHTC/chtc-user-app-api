"""What a group grants access to"""
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from userapp.core.models.tables import Group, GroupMember, Project, SubmitNode, with_member_count
from userapp.core.services.membership import ancestor_group_ids, member_group_paths, member_of_paths, \
    add_member, add_users, create_group, get_live_group, lock_membership, set_owner_group


async def group_access(session: AsyncSession, group_id: int) -> dict:
    """Every access object that reaches this group: the ones that reference it, and the ones that
    reference a group it is a member of (directly or not). via holds the paths, from the
    referenced group down to this one, that make the second kind apply."""

    via_by_group: dict[int, list[list[int]]] = {group_id: []}
    paths = await member_of_paths(session, group_id)
    for ancestor_id in await ancestor_group_ids(session, group_id):
        via_by_group[ancestor_id] = paths.get(ancestor_id, [])
    ids = list(via_by_group)

    projects = []
    for project in (await session.execute(
        select(Project).where((Project.pi_group_id.in_(ids)) | (Project.project_group_id.in_(ids)))
    )).scalars():
        for role, referenced in (("pi_group", project.pi_group_id), ("project_group", project.project_group_id)):
            if referenced in via_by_group:
                projects.append({
                    "project_id": project.id,
                    "name": project.name,
                    "display_name": project.display_name,
                    "as": role,
                    "group_id": referenced,
                    "via": via_by_group[referenced],
                })
    projects.sort(key=lambda p: (p["project_id"], p["as"]))

    submit_nodes = [
        {"id": node.id, "name": node.name, "group_id": node.group_id, "via": via_by_group[node.group_id]}
        for node in (await session.execute(
            select(SubmitNode).where(SubmitNode.group_id.in_(ids)).order_by(SubmitNode.id)
        )).scalars()
    ]

    return {"projects": projects, "submit_nodes": submit_nodes}


async def _with_path_names(session: AsyncSession, entries: list[dict]) -> list[dict]:
    """Adds path_names, the display names along each entry's paths, in one lookup"""

    ids = {group_id for entry in entries for path in entry["paths"] for group_id in path}
    names = dict((await session.execute(select(Group.id, Group.display_name).where(Group.id.in_(ids)))).all()) if ids else {}
    for entry in entries:
        entry["path_names"] = [[names.get(group_id, f"#{group_id}") for group_id in path] for path in entry["paths"]]
    return entries


async def _live_groups(session: AsyncSession, ids, member_count: bool = False) -> dict[int, Group]:
    if not ids:
        return {}
    stmt = select(Group).where(Group.id.in_(ids), Group.deleted_at.is_(None)).order_by(Group.display_name, Group.id)
    rows = (await session.execute(with_member_count(stmt) if member_count else stmt)).scalars()
    return {group.id: group for group in rows}


async def project_sub_groups(session: AsyncSession, project: Project) -> list[dict]:
    """Groups that are members of the project group at any depth, with the paths from the
    project group down to them. The pi group is a member by design but has its own PIs page, so
    it and the paths through it are left out."""

    if project.project_group_id is None:
        return []
    paths = {}
    for gid, group_paths in (await member_group_paths(session, project.project_group_id)).items():
        kept = [path for path in group_paths if path[1] != project.pi_group_id]
        if kept:
            paths[gid] = kept
    groups = await _live_groups(session, paths.keys(), member_count=True)
    return await _with_path_names(session, [{"group": group, "paths": paths[gid]} for gid, group in groups.items()])


async def project_managers_group_id(session: AsyncSession, project: Project) -> int | None:
    """The group that owns the project group: the project's managers"""

    if project.project_group_id is None:
        return None
    return await session.scalar(select(Group.owner_group_id).where(Group.id == project.project_group_id))


async def project_collaborations(session: AsyncSession, project: Project) -> list[Group]:
    """Every live group the project's managers group owns that is neither the project group nor
    one of its sub-groups"""

    managers_id = await project_managers_group_id(session, project)
    if managers_id is None:
        return []
    owned = (await session.execute(with_member_count(
        select(Group).where(
            Group.owner_group_id == managers_id,
            Group.id != project.project_group_id,
            Group.deleted_at.is_(None),
        ).order_by(Group.display_name, Group.id)
    ))).scalars().all()
    in_project = set(await member_group_paths(session, project.project_group_id))
    return [group for group in owned if group.id not in in_project]


async def create_project_group(
    session: AsyncSession,
    *,
    project: Project,
    role: Literal["sub_group", "collaboration"],
    actor_id: int | None,
    display_name: str,
    unix_name: str | None = None,
    unix_gid: int | None = None,
    description: str | None = None,
    user_ids: list[int] = (),
    group_ids: list[int] = (),
) -> Group:
    """Creates a group owned by the project's managers group. A sub-group also becomes a member of
    the project group; a collaboration does not. user_ids and group_ids become direct members."""

    managers_id = await project_managers_group_id(session, project)
    if managers_id is None:
        raise HTTPException(status_code=400, detail=f"Project {project.id} has no project group with a managers group")

    group = await create_group(
        session, actor_id=actor_id, display_name=display_name, unix_name=unix_name, unix_gid=unix_gid,
        description=description, owner_group_id=managers_id,
        created_for={"entity": "project", "entity_id": project.id, "role": role},
    )
    if role == "sub_group":
        await add_member(session, group_id=project.project_group_id, actor_id=actor_id, member_group_id=group.id)
    await add_users(session, group_id=group.id, user_ids=user_ids, actor_id=actor_id)
    for member_group_id in dict.fromkeys(group_ids):
        await add_member(session, group_id=group.id, actor_id=actor_id, member_group_id=member_group_id)

    await session.refresh(group)
    return group



async def adopt_project_group(
    session: AsyncSession,
    *,
    project: Project,
    group_id: int,
    role: Literal["sub_group", "collaboration"],
    actor_id: int | None,
) -> Group:
    """Makes an existing group with no owner part of the project: the managers group becomes its
    owner, and a sub-group also becomes a direct member of the project group. A group already in
    the project group cannot become a collaboration, since that makes it a sub-group."""

    managers_id = await project_managers_group_id(session, project)
    if managers_id is None:
        raise HTTPException(status_code=400, detail=f"Project {project.id} has no project group with a managers group")

    await lock_membership(session)
    group = await get_live_group(session, group_id)
    if group.owner_group_id is not None:
        raise HTTPException(status_code=409, detail=f"Group {group_id} already has an owner group ({group.owner_group_id})")

    if role == "sub_group":
        direct = await session.scalar(select(GroupMember.id).where(
            GroupMember.group_id == project.project_group_id, GroupMember.member_group_id == group_id,
        ))
        if direct is None:
            await add_member(session, group_id=project.project_group_id, actor_id=actor_id, member_group_id=group_id)
    elif group_id in await member_group_paths(session, project.project_group_id):
        raise HTTPException(
            status_code=400, detail=f"Group {group_id} is in the project group, so it can only be a sub-group",
        )

    # Checks for an ownership loop, e.g. the project's pi group, which owns the managers group
    return await set_owner_group(session, group_id=group_id, owner_group_id=managers_id, actor_id=actor_id)


async def project_access_groups(session: AsyncSession, project: Project) -> list[dict]:
    """The unix groups (a unix_gid set) that contain the project group, one of its sub-groups or
    one of its collaborations, directly or not, with the paths from each down to the project's group"""

    if project.project_group_id is None:
        return []
    sources = {project.project_group_id}
    sources |= {entry["group"].id for entry in await project_sub_groups(session, project)}
    sources |= {group.id for group in await project_collaborations(session, project)}

    paths: dict[int, list[list[int]]] = {}
    for source_id in sorted(sources):
        for ancestor_id, ancestor_paths in (await member_of_paths(session, source_id)).items():
            # A project group inside another one is listed in its own table, not as access
            if ancestor_id not in sources:
                paths.setdefault(ancestor_id, []).extend(ancestor_paths)

    groups = await _live_groups(session, paths.keys())
    entries = [
        {"group": group, "paths": sorted(paths[gid], key=lambda path: (len(path), path))}
        for gid, group in groups.items() if group.unix_gid is not None
    ]
    return await _with_path_names(session, entries)
