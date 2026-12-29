from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, ConfigDict, Field, computed_field, model_validator
import re

from userapp.core.models.enum import EntityManagerEnum
from userapp.core.schemas.general import BaseModel


def unix_name_validator(name: str) -> str:
    if name is None:
        return name

    if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_-]*', name):
        raise ValueError(
            "unix_name must start with a letter or underscore and contain only letters, digits, underscores and hyphens.")
    if len(name) > 32:
        raise ValueError("unix_name must be at most 32 characters long.")
    return name


def display_name_validator(name: str) -> str:
    if name is None:
        return name

    name = name.strip()
    if not name:
        raise ValueError("display_name cannot be blank.")
    return name


class GroupTableSchema(BaseModel):
    """Used to represent a group as stored in the database"""

    model_config = ConfigDict(extra='ignore')

    id: Optional[int] = Field(default=None)
    unix_name: Optional[str] = Field(default=None)
    display_name: str
    unix_gid: Optional[int] = Field(default=None)
    owner_group_id: Optional[int] = Field(default=None)
    description: Optional[str] = Field(default=None)
    managed_by: EntityManagerEnum = EntityManagerEnum.APPLICATION
    deleted_at: Optional[datetime] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)
    updated_at: Optional[datetime] = Field(default=None)


class GroupPost(BaseModel):

    display_name: Annotated[str, AfterValidator(display_name_validator)]
    # Only for unix groups; required with unix_gid
    unix_name: Annotated[Optional[str], AfterValidator(unix_name_validator)] = Field(default=None)
    unix_gid: Optional[int] = Field(default=None)
    description: Optional[str] = Field(default=None)
    # The external system that syncs the group's user members, or APPLICATION for none
    managed_by: EntityManagerEnum = EntityManagerEnum.APPLICATION
    owner_group_id: Optional[int] = Field(default=None)
    # "owners" / "owners_and_managers" also create the administrator groups that own the new group
    administration: Literal["none", "owners", "owners_and_managers"] = "none"

    @model_validator(mode="after")
    def check_unix_gid_has_unix_name(self):
        if self.unix_gid is not None and self.unix_name is None:
            raise ValueError("A group with a unix_gid needs a unix_name.")
        return self


class ProjectGroupPost(BaseModel):
    """Body of POST /projects/{id}/sub_groups and /collaborations. The project's managers group
    owns the new group; user_ids and group_ids become its first direct members."""

    display_name: Annotated[str, AfterValidator(display_name_validator)]
    unix_name: Annotated[Optional[str], AfterValidator(unix_name_validator)] = Field(default=None)
    unix_gid: Optional[int] = Field(default=None)
    description: Optional[str] = Field(default=None)
    user_ids: list[int] = Field(default_factory=list)
    group_ids: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_unix_gid_has_unix_name(self):
        if self.unix_gid is not None and self.unix_name is None:
            raise ValueError("A group with a unix_gid needs a unix_name.")
        return self


class GroupPatch(BaseModel):
    """Body of PUT /groups/{id}. Only fields that are sent change. Staff only, description included."""

    display_name: Annotated[Optional[str], AfterValidator(display_name_validator)] = Field(default=None)
    unix_name: Annotated[Optional[str], AfterValidator(unix_name_validator)] = Field(default=None)
    unix_gid: Optional[int] = Field(default=None)
    description: Optional[str] = Field(default=None)
    managed_by: Optional[EntityManagerEnum] = Field(default=None)
    owner_group_id: Optional[int] = Field(default=None)


class GroupGet(BaseModel):

    id: int
    unix_name: Optional[str] = Field(default=None)
    display_name: str
    unix_gid: Optional[int] = Field(default=None)
    owner_group_id: Optional[int] = Field(default=None)
    # The owner group's display_name, so a list of groups can name each owner without a lookup
    owner_group_name: Optional[str] = Field(default=None)
    # Distinct users in the group, directly or through groups in it; only the group list, a single
    # group and a project's sub-groups and collaborations include it
    member_count: Optional[int] = Field(default=None)
    description: Optional[str] = Field(default=None)
    managed_by: EntityManagerEnum
    deleted_at: Optional[datetime] = Field(default=None)
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def name(self) -> Optional[str]:
        """The unix_name again, for clients written before display_name. Use unix_name or display_name."""
        return self.unix_name


class GroupMemberPost(BaseModel):
    """Add a user or a group as a direct member; exactly one of user_id / group_id"""

    user_id: Optional[int] = Field(default=None)
    group_id: Optional[int] = Field(default=None)

    @model_validator(mode="after")
    def check_exactly_one_member(self):
        if (self.user_id is None) == (self.group_id is None):
            raise ValueError("Exactly one of user_id or group_id must be provided.")
        return self


class GroupMemberGet(BaseModel):
    """A direct membership row"""

    id: int
    group_id: int
    # The lookup fields only: group and project owners read these rows, and GET /users shows
    # them no more than this
    member_user: Optional["UserLookupGet"] = Field(default=None)
    member_group: Optional[GroupGet] = Field(default=None)
    created_at: datetime


class GroupMemberOfGet(BaseModel):
    """A group that contains another group, and every path through which it does"""

    group: GroupGet
    paths: list[list[int]]


class GroupPathsGet(BaseModel):
    """A group related to a project's group, every path that relates them (group ids, from the
    containing group down) and the display names along each path"""

    group: GroupGet
    paths: list[list[int]]
    path_names: list[list[str]]


class UserSetPost(BaseModel):
    """A set of users: the members of group_ids together with user_ids. A group's members are its
    effective members, or with direct only the users added to the group itself."""

    group_ids: list[int] = Field(default_factory=list, max_length=100)
    user_ids: list[int] = Field(default_factory=list, max_length=5000)
    direct: bool = False


class GroupComparePost(BaseModel):
    """Body of POST /groups/compare"""

    left: UserSetPost
    right: UserSetPost


class GroupCompareGet(BaseModel):
    """The users of two sets split three ways, each list ordered by name then id"""

    only_left: list["UserLookupGet"]
    both: list["UserLookupGet"]
    only_right: list["UserLookupGet"]


class GroupUserRemovalGet(BaseModel):
    """Result of removing a user from a group and the groups in it"""

    removed_from: list[GroupGet]
    # How the user still reaches the group, through memberships the caller could not remove;
    # empty when the user is no longer a member at all
    remaining_paths: list[list[int]] = Field(default_factory=list)
    remaining_path_names: list[list[str]] = Field(default_factory=list)
