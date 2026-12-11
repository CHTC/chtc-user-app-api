from datetime import datetime
from typing import Optional

from pydantic import HttpUrl, field_serializer, ConfigDict, Field, model_validator

from userapp.core.schemas.general import BaseModel

class ProjectTableSchema(BaseModel):
    """Used to represent a project as stored in the database"""

    model_config = ConfigDict(extra='ignore')

    id:  Optional[int] = Field(default=None)
    name: str
    display_name: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    pi_group_id: Optional[int] = Field(default=None)
    project_group_id: Optional[int] = Field(default=None)
    staff1: Optional[int] = Field(default=None)
    staff2: Optional[int] = Field(default=None)
    status: Optional[str] = Field(default=None)
    access: Optional[str] = Field(default=None)
    accounting_group: str
    url: Optional[HttpUrl] = Field(default=None)
    date: Optional[datetime] = Field(default=None)
    ticket: Optional[int] = Field(default=None)
    last_contact: Optional[datetime] = Field(default=None)
    college_and_department_id: Optional[int] = Field(default=None)
    fos_id: Optional[str] = Field(default=None)

class CollegeAndDepartmentGet(BaseModel):
    id: Optional[int] = Field(default=None)
    college: Optional[str] = Field(default=None)
    department: Optional[str] = Field(default=None)

class FieldsOfScienceGet(BaseModel):
    fos_id: str
    sed_cip_title: Optional[str] = Field(default=None)
    broad_field: Optional[str] = Field(default=None)
    major_field: Optional[str] = Field(default=None)
    detailed_field: Optional[str] = Field(default=None)

class ProjectGet(ProjectTableSchema):

    # Lookup fields only: PIs and project administrators read projects too
    staff1: Optional["UserLookupGet"] = Field(default=None, validation_alias='staff1_user')
    staff2: Optional["UserLookupGet"] = Field(default=None, validation_alias='staff2_user')

    @field_serializer('url')
    def serialize_url(self, url):
        return str(url) if url is not None else None

class ProjectGetFull(ProjectGet):

    college_and_department: Optional[CollegeAndDepartmentGet] = Field(default=None)
    field_of_science: Optional[FieldsOfScienceGet] = Field(default=None)

class ProjectPost(BaseModel):

    name: str
    display_name: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    # When neither group is given, the pi, managers and project groups are created with the project
    pi_group_id: Optional[int] = Field(default=None)
    project_group_id: Optional[int] = Field(default=None)
    # Seeded into the pi group with the project
    pi_ids: Optional[list[int]] = Field(default=None)
    staff1: Optional[int] = Field(default=None)
    staff2: Optional[int] = Field(default=None)
    status: Optional[str] = Field(default=None)
    access: Optional[str] = Field(default=None)
    accounting_group: str
    url: Optional[HttpUrl] = Field(default=None)
    college_and_department_id: Optional[int] = Field(default=None)
    fos_id: Optional[str] = Field(default=None)
    ticket: Optional[int] = Field(default=None)
    last_contact: Optional[datetime] = Field(default=None)

    @field_serializer('url')
    def serialize_url(self, url):
        return str(url) if url is not None else None

# A project keeps the pi and project groups it was created with
IMMUTABLE_PROJECT_FIELDS = ("pi_group_id", "project_group_id")

class ProjectPatch(BaseModel):

    name: Optional[str] = Field(default=None)
    display_name: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    staff1: Optional[int] = Field(default=None)
    staff2: Optional[int] = Field(default=None)
    status: Optional[str] = Field(default=None)
    access: Optional[str] = Field(default=None)
    accounting_group: Optional[str] = Field(default=None)
    url: Optional[HttpUrl] = Field(default=None)
    college_and_department_id: Optional[int] = Field(default=None)
    fos_id: Optional[str] = Field(default=None)
    ticket: Optional[int] = Field(default=None)
    last_contact: Optional[datetime] = Field(default=None)

    @model_validator(mode="before")
    @classmethod
    def reject_group_changes(cls, values):
        # Rejected rather than ignored, so a caller is not told a change it asked for was made
        if isinstance(values, dict) and (sent := [f for f in IMMUTABLE_PROJECT_FIELDS if f in values]):
            raise ValueError(f"A project's groups cannot be changed: {sent}")
        return values

    @field_serializer('url')
    def serialize_url(self, url):
        return str(url) if url is not None else None
