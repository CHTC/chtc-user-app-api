
from fastapi import APIRouter, Depends, Response, HTTPException
from sqlalchemy import select

from userapp.core.models.enum import AuditActionEnum
from userapp.core.models.tables import Group as GroupTable, GroupMember, with_member_count
from userapp.core.models.views import GroupMembersView
from userapp.core.schemas.general import GroupMembersView as GroupMembersViewSchema, GroupMembersLookupView
from userapp.core.schemas.groups import GroupGet, GroupPost, GroupPatch, GroupMemberGet, GroupMemberPost, \
    GroupMemberOfGet, GroupUserRemovalGet, GroupComparePost, GroupCompareGet
from userapp.core.schemas.group_access import GroupAccessGet
from userapp.core.schemas.users import UserLookupGet
from userapp.core.services import audit, membership
from userapp.core.services.access import group_access
from userapp.db import session_generator
from userapp.query_parser import get_filter_query_params
from userapp.api.routes.security import check_is_admin, check_can_administer_group, \
    check_can_view_group, get_user_from_cookie, is_admin
from userapp.api.util import list_select_stmt, get_one_endpoint
from userapp.api.routes._util import check_filter_columns

GroupMemberGet.model_rebuild(_types_namespace={'UserLookupGet': UserLookupGet})
GroupCompareGet.model_rebuild(_types_namespace={'UserLookupGet': UserLookupGet})


router = APIRouter(
    prefix="/groups",
    tags=["Groups"],
    responses={
        404: {
            "description": "Not found"
        }
    }
)


def _actor_id(user_token) -> int | None:
    # API tokens and ALLOW_ADMIN_ACCESS have no user behind them, so those act as the system
    return user_token.user_id if user_token else None


@router.get("")
async def get_groups(
    response: Response,
    page: int = 0,
    page_size: int = 100,
    include_deleted: bool = False,
    administered: bool = False,
    filter_query_params=Depends(get_filter_query_params),
    session=Depends(session_generator),
    is_admin=Depends(is_admin),
    user_token=Depends(get_user_from_cookie),
) -> list[GroupGet]:
    """Staff list every group. Anyone else lists only the live groups they administer (an empty
    list when that is none): owners add users, not groups, so they have no need to pick from every
    group. administered=true is accepted for clients that send it and changes nothing. Deleted groups are left out unless staff ask for them."""

    if not is_admin and user_token is None:
        raise HTTPException(status_code=403, detail="User is not an admin")

    # include_deleted and administered are this route's own parameters, not column filters
    filter_query_params = [param for param in filter_query_params if param[0] not in ("include_deleted", "administered")]

    select_stmt = with_member_count(select(GroupTable))
    if is_admin:
        if not include_deleted:
            select_stmt = select_stmt.where(GroupTable.deleted_at.is_(None))
    else:
        select_stmt = select_stmt.where(
            GroupTable.deleted_at.is_(None),
            GroupTable.id.in_(await membership.administrable_group_ids(session, user_token.user_id)),
        )

    return await list_select_stmt(
        session, select_stmt, GroupTable, response, filter_query_params, page, page_size,
        default_order_by=[GroupTable.id],
    )


@router.post("", status_code=201, dependencies=[Depends(check_is_admin)])
async def create_group(group: GroupPost, session=Depends(session_generator), user_token=Depends(get_user_from_cookie)) -> GroupGet:
    return await membership.create_group(
        session,
        actor_id=_actor_id(user_token),
        display_name=group.display_name,
        unix_name=group.unix_name,
        unix_gid=group.unix_gid,
        description=group.description,
        managed_by=group.managed_by,
        owner_group_id=group.owner_group_id,
        administration=group.administration,
    )


@router.get("/{group_id}", dependencies=[Depends(check_can_view_group)])
async def get_group(group_id: int, session=Depends(session_generator)) -> GroupGet:
    group = await session.scalar(with_member_count(select(GroupTable).where(GroupTable.id == group_id)))
    if group is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return group


@router.put("/{group_id}", status_code=200, dependencies=[Depends(check_is_admin)])
async def update_group(
    group_id: int,
    group: GroupPatch,
    session=Depends(session_generator),
    user_token=Depends(get_user_from_cookie),
) -> GroupGet:
    """Staff only: owners administer a group's members, never its metadata"""

    sent = group.model_fields_set
    if "display_name" in sent and group.display_name is None:
        raise HTTPException(status_code=400, detail="A group's display_name cannot be removed")
    if "managed_by" in sent and group.managed_by is None:
        raise HTTPException(status_code=400, detail="managed_by cannot be removed; use APPLICATION for a group no system syncs")

    actor_id = _actor_id(user_token)
    db_group = await membership.get_live_group(session, group_id)

    # The database refuses a unix_gid without a unix_name too; this says so instead of a 500
    unix_name = group.unix_name if "unix_name" in sent else db_group.unix_name
    unix_gid = group.unix_gid if "unix_gid" in sent else db_group.unix_gid
    if unix_gid is not None and unix_name is None:
        raise HTTPException(status_code=400, detail="A group with a unix_gid needs a unix_name")

    # Ownership goes through the service: it holds the lock and checks for loops
    if "owner_group_id" in sent:
        await membership.set_owner_group(session, group_id=group_id, owner_group_id=group.owner_group_id, actor_id=actor_id)

    changes = {}
    for field in ("display_name", "unix_name", "unix_gid", "description", "managed_by"):
        if field not in sent:
            continue
        old, new = getattr(db_group, field), getattr(group, field)
        if old != new:
            changes[field] = {"old": audit.json_value(old), "new": audit.json_value(new)}
            setattr(db_group, field, new)

    if changes:
        await session.flush()
        await audit.log(
            session,
            action=AuditActionEnum.metadata_changed,
            actor_id=actor_id,
            group_id=group_id,
            details={"changes": changes},
        )

    await session.refresh(db_group)
    return db_group


@router.post("/{group_id}/unix_gid", dependencies=[Depends(check_is_admin)])
async def allocate_group_unix_gid(group_id: int, session=Depends(session_generator), user_token=Depends(get_user_from_cookie)) -> GroupGet:
    """Give the group the lowest free unix gid, the way new groups used to get one on insert"""

    return await membership.allocate_unix_gid(session, group_id=group_id, actor_id=_actor_id(user_token))


@router.delete("/{group_id}", status_code=204, dependencies=[Depends(check_is_admin)])
async def delete_group(group_id: int, session=Depends(session_generator), user_token=Depends(get_user_from_cookie)) -> None:
    """Soft delete: removes the group's memberships and clears everything that pointed at it"""

    await membership.delete_group(session, group_id=group_id, actor_id=_actor_id(user_token))


@router.get("/{group_id}/members", dependencies=[Depends(check_can_view_group)])
async def get_group_members(
    group_id: int,
    response: Response,
    page: int = 0,
    page_size: int = 100,
    filter_query_params=Depends(get_filter_query_params),
    session=Depends(session_generator),
    is_admin=Depends(is_admin),
) -> list[GroupMembersViewSchema] | list[GroupMembersLookupView]:
    """Every user with access through the group, and how (direct, or the group paths that grant it).
    Non-staff (owners) see only each user's name, netid and email1, and filter on what they see."""

    if not is_admin:
        check_filter_columns(filter_query_params, set(GroupMembersLookupView.model_fields))
    await get_one_endpoint(session, GroupTable, group_id)

    select_stmt = select(GroupMembersView).where(GroupMembersView.group_id == group_id)
    rows = await list_select_stmt(
        session, select_stmt, GroupMembersView, response, filter_query_params, page, page_size,
        default_order_by=[GroupMembersView.user_id],
    )
    if is_admin:
        return rows
    return [GroupMembersLookupView.model_validate(row) for row in rows]


@router.get("/{group_id}/direct_members", dependencies=[Depends(check_can_view_group)])
async def get_group_direct_members(
    group_id: int,
    response: Response,
    page: int = 0,
    page_size: int = 100,
    filter_query_params=Depends(get_filter_query_params),
    session=Depends(session_generator),
) -> list[GroupMemberGet]:
    """The membership rows of this group: the users and groups added to it directly"""

    await get_one_endpoint(session, GroupTable, group_id)

    select_stmt = select(GroupMember).where(GroupMember.group_id == group_id)
    return await list_select_stmt(
        session, select_stmt, GroupMember, response, filter_query_params, page, page_size,
        default_order_by=[GroupMember.id],
    )


@router.post("/{group_id}/members", status_code=201)
async def add_group_member(
    group_id: int,
    member: GroupMemberPost,
    session=Depends(session_generator),
    can_administer=Depends(check_can_administer_group),
    is_admin=Depends(is_admin),
    user_token=Depends(get_user_from_cookie),
) -> GroupMemberGet:
    """Add a user or a group as a direct member. Owners add users; only staff add groups."""

    if member.group_id is not None and not is_admin:
        raise HTTPException(status_code=403, detail="Only staff can add a group as a member")

    return await membership.load_member(session, await membership.add_member(
        session,
        group_id=group_id,
        actor_id=_actor_id(user_token),
        user_id=member.user_id,
        member_group_id=member.group_id,
    ))


@router.delete("/{group_id}/members/users/{user_id}", status_code=204, dependencies=[Depends(check_can_administer_group)])
async def remove_group_user_member(group_id: int, user_id: int, session=Depends(session_generator), user_token=Depends(get_user_from_cookie)) -> None:
    await membership.remove_member(session, group_id=group_id, actor_id=_actor_id(user_token), user_id=user_id)


@router.delete("/{group_id}/members/users/{user_id}/recursive", dependencies=[Depends(check_can_administer_group)])
async def remove_group_user_member_recursively(
    group_id: int,
    user_id: int,
    session=Depends(session_generator),
    is_admin=Depends(is_admin),
    user_token=Depends(get_user_from_cookie),
) -> GroupUserRemovalGet:
    """Remove the user from this group and from every group in it, at any depth, that the caller
    administers. The response lists the groups the user left and any paths by which the user still
    reaches this group, through groups the caller does not administer."""

    removed = await membership.remove_user_from_group_tree(
        session, group_id=group_id, user_id=user_id, actor_id=_actor_id(user_token), is_staff=is_admin,
    )
    remaining = await session.scalar(
        select(GroupMembersView).where(GroupMembersView.group_id == group_id, GroupMembersView.user_id == user_id)
    )
    return GroupUserRemovalGet(
        removed_from=removed,
        remaining_paths=remaining.paths if remaining else [],
        remaining_path_names=remaining.path_names if remaining else [],
    )


@router.delete("/{group_id}/members/groups/{member_id}", status_code=204, dependencies=[Depends(check_is_admin)])
async def remove_group_group_member(group_id: int, member_id: int, session=Depends(session_generator), user_token=Depends(get_user_from_cookie)) -> None:
    """Staff only: owners administer a group's users, not its member groups"""

    await membership.remove_member(session, group_id=group_id, actor_id=_actor_id(user_token), member_group_id=member_id)


@router.get("/{group_id}/access", dependencies=[Depends(check_can_view_group)])
async def get_group_access(group_id: int, session=Depends(session_generator)) -> GroupAccessGet:
    """Every access object the group is associated with: the projects and submit nodes that reference
    it, and those that reference a group it is a member of (with the paths that make them apply).
    A deleted group is still readable here, its access is simply empty."""

    await get_one_endpoint(session, GroupTable, group_id)
    return await group_access(session, group_id)


@router.get("/{group_id}/member_of", dependencies=[Depends(check_can_view_group)])
async def get_group_member_of(group_id: int, session=Depends(session_generator)) -> list[GroupMemberOfGet]:
    """The groups this group is a member of, directly or through other groups, with every path"""

    await get_one_endpoint(session, GroupTable, group_id)

    paths = await membership.member_of_paths(session, group_id)
    if not paths:
        return []
    groups = (await session.execute(
        select(GroupTable).where(GroupTable.id.in_(paths.keys())).order_by(GroupTable.id)
    )).scalars().all()
    return [{"group": group, "paths": paths[group.id]} for group in groups]


async def check_can_compare(
    body: GroupComparePost,
    session=Depends(session_generator),
    is_admin=Depends(is_admin),
    user_token=Depends(get_user_from_cookie),
) -> None:
    """Staff, or a caller who administers every group either set names; one who names users only
    must administer some group, as looking users up requires"""

    if is_admin:
        return
    if user_token is not None:
        group_ids = set(body.left.group_ids) | set(body.right.group_ids)
        if group_ids:
            allowed = await membership.administrable_group_ids(session, user_token.user_id)
            if group_ids <= allowed:
                return
        elif await membership.administers_any_group(session, user_token.user_id):
            return
    raise HTTPException(status_code=403, detail="User may not compare these groups")


@router.post("/compare", dependencies=[Depends(check_can_compare)])
async def compare_groups(body: GroupComparePost, session=Depends(session_generator)) -> GroupCompareGet:
    """The users of two sets, each the members of its group_ids (effective members, or with direct
    only the users added to the groups themselves) together with its user_ids, split into those
    only in left, those in both and those only in right. Staff, or a caller who administers every
    group named. 404 for a group that does not exist or is deleted, or a user that does not exist."""

    return await membership.compare_user_sets(
        session,
        (body.left.group_ids, body.left.user_ids, body.left.direct),
        (body.right.group_ids, body.right.user_ids, body.right.direct),
    )
