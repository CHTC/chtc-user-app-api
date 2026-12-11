from typing import Optional

from pydantic import Field

from userapp.core.schemas.general import BaseModel

class SubmitNodeTableSchema(BaseModel):
    """Used to represent a submit node as stored in the database"""

    id: Optional[int] = Field(default=None)
    name: str
    group_id: Optional[int] = Field(default=None)

class SubmitNodeGet(SubmitNodeTableSchema):
    """SubmitNodeTableSchema as returned: stored submit nodes always have an id"""

    id: int

class SubmitNodePost(BaseModel):
    name: str
    group_id: Optional[int] = Field(default=None)

class SubmitNodePatch(BaseModel):
    name: str
    group_id: Optional[int] = Field(default=None)
