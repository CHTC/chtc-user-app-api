# Signed off by Cannon Lock 2025-11-03

from fastapi import APIRouter, Depends, Request, Response, HTTPException
from typing import List

from sqlalchemy import select, delete

from userapp.core.models.views import GroupUserView
from userapp.core.schemas.user_group import UserGroupPost, UserGroupPatch
from userapp.db import session_generator
from userapp.query_parser import get_filter_query_params
from userapp.api.routes.security import check_is_admin
from userapp.api.routes._util import _get_group_user, _patch_user_group
from userapp.api.webhooks import set_webhook_data
from userapp.api.util import list_endpoint, get_one_endpoint, create_one_endpoint, update_one_endpoint, list_select_stmt, \
    delete_one_endpoint
from userapp.core.schemas.general import Relationship, GroupUserView as GroupUserViewSchema, UserGroupView as UserGroupViewSchema
from userapp.core.schemas.groups import GroupGet, GroupPost, GroupPatch
from userapp.core.schemas.users import UserGet

GroupGet.model_rebuild(_types_namespace={'UserGet': UserGet})
from userapp.core.models.tables import User as UserTable, Group as GroupTable, UserGroup


router = APIRouter(
    prefix="/groups",
    tags=["Groups"],
    dependencies=[Depends(check_is_admin)],
    responses={
        404: {
            "description": "Not found"
        }
    }
)

@router.get("")
async def get_groups(response: Response, page: int = 0, page_size: int = 100, filter_query_params=Depends(get_filter_query_params), session=Depends(session_generator)) -> list[GroupGet]:
    return await list_endpoint(session, GroupTable, response, filter_query_params, page, page_size)


@router.delete("/{group_id}", status_code=204)
async def delete_group(request: Request, group_id: int, session=Depends(session_generator)) -> None:
    group = await get_one_endpoint(session, GroupTable, group_id)
    set_webhook_data(request, GroupGet, group)
    await delete_one_endpoint(session, GroupTable, group_id)

@router.get("/{group_id}")
async def get_group(group_id: int, session=Depends(session_generator)) -> GroupGet:
    return await get_one_endpoint(session, GroupTable, group_id)


@router.post("", status_code=201)
async def create_group(group: GroupPost, session=Depends(session_generator)) -> GroupGet:
    return await create_one_endpoint(session, GroupTable, group)


@router.put("/{group_id}", status_code=200)
async def update_group(group_id: int, group: GroupPatch, session=Depends(session_generator)) -> GroupGet:
    return await update_one_endpoint(session, GroupTable, group_id, group)


@router.get("/{group_id}/users")
async def get_group_users(group_id: int, response: Response, page: int = 0, page_size: int = 100, filter_query_params=Depends(get_filter_query_params), session=Depends(session_generator)) -> List[GroupUserViewSchema]:
    """Get users associated with a group"""

    select_stmt = select(GroupUserView).where(GroupUserView.group_id == group_id)
    return await list_select_stmt(session, select_stmt, GroupUserView, response, filter_query_params, page, page_size)

@router.post("/{group_id}/users", status_code=201)
async def add_user_to_group(request: Request, group_id: int, user: UserGroupPost, session=Depends(session_generator)) -> dict:
    """Add user to a group"""

    user_group = UserGroup(group_id=group_id, **user.model_dump(exclude_unset=True))
    session.add(user_group)
    await session.flush()

    # The response is only a message, so record the new membership for webhooks
    group_user = await _get_group_user(session, group_id, user.user_id)
    set_webhook_data(request, GroupUserViewSchema, group_user)

    return {"message": "Users added to group successfully"}


@router.delete("/{group_id}/users/{user_id}", status_code=204)
async def remove_user_from_group(request: Request, group_id: int, user_id: int, session=Depends(session_generator)) -> None:
    """Remove user from a group"""

    group_user = await _get_group_user(session, group_id, user_id)
    set_webhook_data(request, GroupUserViewSchema, group_user)

    result = await session.execute(
        delete(UserGroup).where(
            UserGroup.group_id == group_id,
            UserGroup.user_id == user_id
        )
    )

    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="User not found in group")


@router.patch("/{group_id}/users/{user_id}")
async def patch_user_in_group(
    group_id: int,
    user_id: int,
    patch: UserGroupPatch,
    session=Depends(session_generator),
) -> UserGroupViewSchema:
    """Patch a user's membership in a group (managed_by)."""
    return await _patch_user_group(session, user_id, group_id, patch)

