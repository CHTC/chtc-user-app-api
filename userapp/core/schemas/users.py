from pydantic import EmailStr, AfterValidator, model_validator, ConfigDict, Field, computed_field
from typing import Optional, Annotated
from datetime import datetime
import re

from userapp.core.schemas.general import JoinedProjectView, UserApplicationView as UserApplicationViewSchema, UserGroupsView
from userapp.core.schemas.note import NoteGet
from userapp.core.schemas.user_submit import UserSubmitGet, UserSubmitPost
from userapp.core.schemas.general import BaseModel
from userapp.core.schemas.groups import GroupGet
from userapp.core.models.enum import PositionEnum


class UserTableSchema(BaseModel):
    """Used to represent a user as stored in the database"""

    model_config = ConfigDict(extra='ignore')

    id: Optional[int] = Field(default=None)
    name: str
    username: Optional[str] = Field(default=None)
    email1: Optional[EmailStr] = Field(default=None)
    email2: Optional[EmailStr] = Field(default=None)
    netid: Optional[str] = Field(default=None)
    netid_exp_datetime: Optional[datetime] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    phone2: Optional[str] = Field(default=None)
    is_admin: Optional[bool] = Field(default=None)
    active: Optional[bool] = Field(default=None)
    date: Optional[datetime] = Field(default=None)
    unix_uid: Optional[int] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)
    updated_at: Optional[datetime] = Field(default=None)
    primary_project_id: Optional[int] = Field(default=None)



class UserGet(BaseModel):
    model_config = ConfigDict(extra='ignore')

    id: Optional[int] = Field(default=None)
    name: str
    username: Optional[str] = Field(default=None)
    email1: Optional[EmailStr] = Field(default=None)
    email2: Optional[EmailStr] = Field(default=None)
    netid: Optional[str] = Field(default=None)
    netid_exp_datetime: Optional[datetime] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    phone2: Optional[str] = Field(default=None)
    is_admin: Optional[bool] = Field(default=None)
    active: Optional[bool] = Field(default=None)
    date: Optional[datetime] = Field(default=None)
    unix_uid: Optional[int] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)
    updated_at: Optional[datetime] = Field(default=None)


    @computed_field
    @property
    def auth_netid(self) -> bool:
        # Check that we can even give them auth_netid with normal conditions
        if not self.active or self.netid is None:
            return False

        # Now we do a switch case for backward compatibility
        # If the have a username that is defined but is different from their netid then we only want to enable auth_username
        if self.username is not None and self.netid != self.username:
            return False

        # Otherwise this is the traditional case where they are active and have a netid so they can auth with it
        return True

    @computed_field
    @property
    def auth_username(self) -> bool:
        """Used for backwards compatibility - returns true if both netid and username are set but different"""

        # First check the correct value are set and the user is active
        if not self.active or self.username is None or self.netid is None:
            return False

        # If the values are set but diverge then we prefer the username
        return self.username != self.netid

class UserGetFull(UserGet):

    # Survives removal from the project's group, so it need not match an entry in projects
    primary_project_id: Optional[int] = Field(default=None)
    notes: list["NoteGet"] = Field(default=[])
    submit_nodes: list["UserSubmitGet"] = Field(default=[])
    projects: list["JoinedProjectView"] = Field(default=[])
    groups: list["UserGroupsView"] = Field(default=[])
    user_forms: list["UserApplicationViewSchema"] = Field(default=[])


class UserLookupGet(BaseModel):
    """All a non-staff caller sees of another user: GET /users for a PI or group owner, member
    lists, audit log entries and a project's staff. Name, netid and email1, plus the id the
    routes address users by."""

    model_config = ConfigDict(extra='ignore')

    id: int
    name: str
    netid: Optional[str] = Field(default=None)
    email1: Optional[EmailStr] = Field(default=None)


class MeGet(UserGetFull):
    """GET /me: the user the session runs as, and the staff member really logged in when that
    user is being viewed as (null otherwise)"""

    impersonator: Optional[UserGet] = Field(default=None)
    # Staff, ALLOW_IMPERSONATE=true and not already viewing as someone: the UI offers "View as"
    can_impersonate: bool = Field(default=False)
    # In the managers group of at least one project (PIs are by default): the UI offers Projects
    manages_projects: bool = Field(default=False)


class UserPost(BaseModel):

    model_config = ConfigDict(extra='ignore')

    name: str
    username: Optional[str] = Field(default=None)
    email1: EmailStr
    email2: Optional[EmailStr] = Field(default=None)
    netid: Optional[str] = Field(default=None)
    netid_exp_datetime: Optional[datetime] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    phone2: Optional[str] = Field(default=None)
    is_admin: Optional[bool] = Field(default=None)
    active: Optional[bool] = Field(default=None)
    unix_uid: Optional[int] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)

    @model_validator(mode="after")
    def check_active_requires_netid(self):
        if self.active and not self.netid:
            raise ValueError("If active is True, netid must be provided.")
        return self


class UserPostFull(UserPost):

    # When given, the user is added to that project's project group
    primary_project_id: Optional[int] = Field(default=None)
    submit_nodes: Optional[list["UserSubmitPost"]] = Field(default=[])


class UserPatch(BaseModel):

    model_config = ConfigDict(extra='ignore')

    name: Optional[str] = Field(default=None)
    email1: Optional[EmailStr] = Field(default=None)
    email2: Optional[EmailStr] = Field(default=None)
    netid: Optional[str] = Field(default=None)
    username: Optional[str] = Field(default=None)
    netid_exp_datetime: Optional[datetime] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    phone2: Optional[str] = Field(default=None)
    is_admin: Optional[bool] = Field(default=None)
    active: Optional[bool] = Field(default=None)
    unix_uid: Optional[int] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)
    # Staff only: a user changing themselves goes through RestrictedUserPatch, which drops it
    primary_project_id: Optional[int] = Field(default=None)



class UserPatchFull(UserPatch):

    submit_nodes: Optional[list[UserSubmitPost]] = Field(default=None)

class RestrictedUserPatch(BaseModel):
    """Used to allow a user to self update limited information"""

    model_config = ConfigDict(extra='ignore')

    name: Optional[str] = Field(default=None)
    email2: Optional[EmailStr] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    phone2: Optional[str] = Field(default=None)
