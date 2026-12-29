from datetime import datetime

from pydantic import ConfigDict, Field, HttpUrl, UrlConstraints
from typing import Annotated, Optional

from userapp.core.models.enum import HttpRequestMethodEnum
from userapp.core.schemas.general import BaseModel


class WebhookTableSchema(BaseModel):
    """Used to represent a webhook as stored in the database"""

    model_config = ConfigDict(extra='ignore')

    id: Optional[int] = Field(default=None)
    method: HttpRequestMethodEnum
    route: str
    url: str
    token: str
    description: Optional[str] = Field(default=None)
    created_by: Optional[int] = Field(default=None)
    created_at: Optional[datetime] = Field(default=None)


class WebhookPost(BaseModel):
    method: HttpRequestMethodEnum
    route: str
    # Deliveries can include personal data
    url: Annotated[HttpUrl, UrlConstraints(allowed_schemes=["https"])]
    token: str = Field(min_length=1)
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
