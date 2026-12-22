from datetime import datetime

from pydantic import ConfigDict, Field, HttpUrl
from typing import Optional

from userapp.core.models.enum import HttpRequestMethodEnum
from userapp.core.schemas.general import BaseModel


class WebhookTableSchema(BaseModel):
    """Used to represent a webhook as stored in the database"""

    model_config = ConfigDict(extra='ignore')

    id: Optional[int] = Field(default=None)
    method: HttpRequestMethodEnum
    route: str
    url: str
    token: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    created_by: Optional[int] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)


class WebhookPost(BaseModel):
    method: HttpRequestMethodEnum
    route: str
    url: HttpUrl
    token: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)


class WebhookGet(BaseModel):
    """The token is left out on purpose: it is write only"""

    id: int
    method: HttpRequestMethodEnum
    route: str
    url: str
    description: Optional[str] = Field(default=None)
    created_by: Optional[int] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)
