"""What a group grants access to"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from userapp.core.models.tables import Group, Project, SubmitNode
from userapp.core.services.membership import ancestor_group_ids, member_group_paths, member_of_paths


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


async def _live_groups(session: AsyncSession, ids) -> dict[int, Group]:
    if not ids:
        return {}
    rows = (await session.execute(
        select(Group).where(Group.id.in_(ids), Group.deleted_at.is_(None)).order_by(Group.display_name, Group.id)
    )).scalars()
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
    groups = await _live_groups(session, paths.keys())
    return await _with_path_names(session, [{"group": group, "paths": paths[gid]} for gid, group in groups.items()])


async def project_managers_group_id(session: AsyncSession, project: Project) -> int | None:
    """The group that owns the project group: the project's managers"""

    if project.project_group_id is None:
        return None
    return await session.scalar(select(Group.owner_group_id).where(Group.id == project.project_group_id))


async def project_collaborations(session: AsyncSession, project: Project) -> list[Group]:
    """Every live group the project's managers group owns, except the project group itself: the
    sub-groups and the collaboration groups (owned by the managers but not in the project group)"""

    managers_id = await project_managers_group_id(session, project)
    if managers_id is None:
        return []
    return list((await session.execute(
        select(Group).where(
            Group.owner_group_id == managers_id,
            Group.id != project.project_group_id,
            Group.deleted_at.is_(None),
        ).order_by(Group.display_name, Group.id)
    )).scalars())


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
