"""What a group grants access to"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from userapp.core.models.tables import Project, SubmitNode
from userapp.core.services.membership import ancestor_group_ids, member_of_paths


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
