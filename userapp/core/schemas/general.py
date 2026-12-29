from datetime import datetime
from typing import Optional, TYPE_CHECKING
from pydantic import BaseModel as PydanticBaseModel, ConfigDict, model_validator, Field, EmailStr, computed_field

from userapp.core.models.enum import PositionEnum, FormStatusEnum, FormTypeEnum, EntityManagerEnum


class BaseModel(PydanticBaseModel):
    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="before")
    @classmethod
    def empty_strs_to_none(cls, values):
        if isinstance(values, dict):
            return {k: (None if v == '' else v) for k, v in values.items()}
        return values

class Relationship(BaseModel):
    """Used to post entities to groups by id"""
    id: int

class PiProjectView(BaseModel):
    user_id: int
    name: Optional[str] = Field(default=None)
    project_id: int
    project_name: str
    project_display_name: Optional[str] = Field(default=None)
    email1: Optional[EmailStr] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    netid: Optional[str] = Field(default=None)

class JoinedProjectLookupView(BaseModel):
    """A project member row as a non-staff caller (a PI or project administrator) sees it: of the
    user, only name, netid and email1"""

    id: Optional[int] = Field(default=None)
    project_id: Optional[int] = Field(default=None)
    project_name: Optional[str] = Field(default=None)
    project_display_name: Optional[str] = Field(default=None)
    project_staff1: Optional["UserLookupGet"] = Field(default=None, validation_alias='staff1_user')
    project_staff2: Optional["UserLookupGet"] = Field(default=None, validation_alias='staff2_user')
    project_status: Optional[str] = Field(default=None)
    project_last_contact: Optional[datetime] = Field(default=None)
    project_accounting_group: Optional[str] = Field(default=None)
    project_pi_group_id: Optional[int] = Field(default=None)
    project_project_group_id: Optional[int] = Field(default=None)

    # From the user's direct membership in the project group; direct is False and the
    # timestamps None when the user only has access through another group
    direct: bool
    created_at: Optional[datetime] = Field(default=None)
    updated_at: Optional[datetime] = Field(default=None)

    is_primary: Optional[bool] = Field(default=None)
    # Effective member of the project's pi group
    is_pi: Optional[bool] = Field(default=None)

    # From the user
    name: str
    netid: Optional[str] = Field(default=None)
    email1: Optional[EmailStr] = Field(default=None)


class JoinedProjectView(JoinedProjectLookupView):
    """A project member row as staff see it"""

    # From the user
    username: Optional[str] = Field(default=None)
    email2: Optional[EmailStr] = Field(default=None)
    netid_exp_datetime: Optional[datetime] = Field(default=None)
    phone1: Optional[str] = Field(default=None)
    phone2: Optional[str] = Field(default=None)
    is_admin: Optional[bool] = Field(default=None)
    active: Optional[bool] = Field(default=None)
    date: Optional[datetime] = Field(default=None)
    unix_uid: Optional[int] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)
    last_note_ticket: Optional[str] = Field(default=None)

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

class UserApplicationView(BaseModel):
    # BaseForm fields
    id: int
    form_type: FormTypeEnum
    status: FormStatusEnum
    created_at: datetime
    updated_at: datetime

    # UserForm fields
    email: Optional[EmailStr] = Field(default=None)
    pi_id: Optional[int] = Field(default=None)
    pi_name: Optional[str] = Field(default=None)
    pi_email: Optional[EmailStr] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)
    content: Optional[dict] = Field(default=None)

class UserApplicationViewFull(UserApplicationView):
    # Relationships
    created_by: Optional["UserGet"] = Field(default=None, validation_alias='created_by_user')
    updated_by: Optional["UserGet"] = Field(default=None, validation_alias='updated_by_user')
    pi_user: Optional["UserGet"] = Field(default=None, validation_alias='pi_user')

class GroupMembersLookupView(BaseModel):
    """A user with access through a known group, and how: direct, or the group paths that grant it.
    What a non-staff caller (a group owner or PI) sees: of the user, only name, netid and email1."""

    group_id: int
    user_id: int
    direct: bool
    # Every path from the group to the user, shortest first, as group ids and as group names
    paths: list[list[int]]
    path_names: list[list[str]]

    # From User table
    name: str
    netid: Optional[str] = Field(default=None)
    email1: Optional[str] = Field(default=None)


class GroupMembersView(GroupMembersLookupView):
    """The same row as staff see it"""

    username: Optional[str] = Field(default=None)
    is_admin: Optional[bool] = Field(default=None)
    active: Optional[bool] = Field(default=None)
    unix_uid: Optional[int] = Field(default=None)
    position: Optional[PositionEnum] = Field(default=None)

class UserGroupsView(BaseModel):
    """A group a known user is an effective member of, and how"""

    user_id: int
    group_id: int
    direct: bool
    paths: list[list[int]]
    path_names: list[list[str]]
    # The user administers the group (effective member of its owner group)
    is_owner: bool

    # From the Group table
    unix_name: Optional[str] = Field(default=None)
    display_name: str
    # The unix_name again, for clients written before display_name
    name: Optional[str] = Field(default=None)
    unix_gid: Optional[int] = Field(default=None)
    owner_group_id: Optional[int] = Field(default=None)
    description: Optional[str] = Field(default=None)
    managed_by: EntityManagerEnum
    deleted_at: Optional[datetime] = Field(default=None)
