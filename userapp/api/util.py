from html import escape
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate
from functools import lru_cache
import smtplib
import logging
import os
from typing import Any, Callable, TypeVar, Union

from fastapi import HTTPException
from fastapi.routing import iter_route_contexts
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import DeclarativeBase
from starlette.responses import Response
from sqlalchemy import select, func
from sqlalchemy.sql.selectable import Select
from sqlalchemy.dialects import postgresql

from userapp.query_parser import QueryParser

logger = logging.getLogger(__name__)

# Database triggers raise exceptions with this prefix on messages that are safe to show the
# caller.
USER_VISIBLE_PREFIX = "user-visible: "


def user_visible_db_message(error: DBAPIError) -> Union[str, None]:
    """Return the user visible message of a database error, or None for any other database error."""

    message = str(error.orig)
    index = message.find(USER_VISIBLE_PREFIX)
    if index == -1:
        return None
    return message[index + len(USER_VISIBLE_PREFIX):].strip()


SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.wiscmail.wisc.edu")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))

T = TypeVar("T", bound=BaseModel)


async def list_select_stmt(
    session,
    select_stmt: Select,
    model: type[DeclarativeBase],
    response: Response,
    filter_query_params,
    page: int = 0,
    page_size: int = 100,
    load_options=None,
    default_order_by=None,
):
    """Generic list endpoint generator"""

    query_parser = QueryParser(columns=model.__table__.c, query_params=filter_query_params)

    paginated_select_stmt = select_stmt \
        .limit(page_size) \
        .offset(page_size * page) \
        .where(query_parser.where_expressions())

    if load_options:
        paginated_select_stmt = paginated_select_stmt.options(*load_options)

    # get_order_by_columns() returns [] (not None) when the request asked for no
    # ordering, so this has to be a truthiness check for the default below to reach.
    if query_parser.get_order_by_columns() and \
            query_parser.get_group_by_column() is None:
        paginated_select_stmt = paginated_select_stmt.order_by(*query_parser.get_order_by_columns())

    elif default_order_by is not None and query_parser.get_group_by_column() is None:
        # LIMIT/OFFSET with no ORDER BY leaves the row order undefined, so paging a
        # table bigger than page_size can repeat rows on one page and skip them on
        # another. Only used when the request didn't specify its own order_by.
        paginated_select_stmt = paginated_select_stmt.order_by(*default_order_by)

    result = await session.execute(paginated_select_stmt)
    results = result.unique().fetchall()

    # Get the total count for pagination
    count_stmt = select(func.count()).select_from(select_stmt.where(query_parser.where_expressions()).subquery())

    num_results_total = await session.execute(count_stmt)
    response.headers["X-Total-Count"] = str(num_results_total.scalar())

    # Depending on the select statement, if you use columns you can return directly, if you use models you need to extract from Row
    return [x[0] for x in results]


async def list_endpoint(
    session,
    model: type[DeclarativeBase],
    response: Response,
    filter_query_params,
    page: int = 0,
    page_size: int = 100,
    load_options=None,
    default_order_by=None
):
    """Generic list endpoint generator"""
    return await list_select_stmt(
        select_stmt=select(model),
        model=model,
        response=response,
        filter_query_params=filter_query_params,
        page=page,
        page_size=page_size,
        session=session,
        load_options=load_options,
        default_order_by=default_order_by,
    )


async def get_one_select_stmt(session, select_stmt: Select, load_options=None, detail: str = "Item not found"):
    """Generic get one for items that aren't looked up by id alone, such as a user in a group"""

    if load_options:
        select_stmt = select_stmt.options(*load_options)
    result = await session.scalar(select_stmt)
    if result is None:
        raise HTTPException(status_code=404, detail=detail)
    return result

async def get_one_endpoint(session, model: type[DeclarativeBase], model_id: Union[str, int], load_options=None):
    """Generic get one endpoint generator"""

    return await get_one_select_stmt(session, select(model).where(model.id == model_id), load_options)

async def create_one_endpoint(session, model: type[DeclarativeBase], item: T, load_options=None):
    """Generic create one endpoint generator"""

    db_item = model(**item.model_dump())
    session.add(db_item)
    await session.flush()  # db_item.id is now available
    await session.refresh(db_item)

    if load_options:
        select_stmt = select(model).where(model.id == db_item.id).options(*load_options)
        db_item = await session.scalar(select_stmt)

    return db_item

async def update_one_endpoint(session, model: type[DeclarativeBase], model_id: Union[str, int], item: T, load_options=None):
    """Generic update one endpoint generator"""

    select_stmt = select(model).where(model.id == model_id)
    db_item = await session.scalar(select_stmt)
    if db_item is None:
        raise HTTPException(status_code=404, detail=f"Item not found")
    for key, value in item.model_dump(exclude_unset=True).items():
        setattr(db_item, key, value)
    await session.flush()
    await session.refresh(db_item)

    if load_options:
        select_stmt = select(model).where(model.id == model_id).options(*load_options)
        db_item = await session.scalar(select_stmt)

    return db_item

async def delete_one_endpoint(session, model: type[DeclarativeBase], model_id: Union[str, int]) -> None:
    """Generic delete one endpoint generator"""

    select_stmt = select(model).where(model.id == model_id)
    db_item = await session.scalar(select_stmt)
    if db_item is None:
        raise HTTPException(status_code=404, detail=f"Item not found")
    await session.delete(db_item)
    await session.flush()

def route_method_lookup(routes, route, method):
    # routes is a tree of included routers; iter_route_contexts walks it
    for r in iter_route_contexts(routes):
        if r.path == route and method in r.methods:
            return True

    return False

def route_path(routes, route) -> str:
    """Full path of a matched route. A route's own path leaves out prefixes added by parent
    routers, so look up its full path in the route tree."""
    return next(
        (rc.path for rc in iter_route_contexts(routes) if rc.original_route is route),
        route.path,
    )

def format_escaped_template(template: str, **kwargs) -> str:
    escaped_kwargs = {
        key: escape(str(value), quote=False)
        for key, value in kwargs.items()
    }
    return template.format(**escaped_kwargs)

def send_email(send_from: str, send_to: Union[str, list], subject: str, text: str, cc: Union[str, list] = None, reply_to: Union[str, list] = None, server=SMTP_SERVER, port=SMTP_PORT):

    # Don't send emails outside of production or when SEND_EMAIL is false
    if os.getenv("PYTHON_ENV") != "production" or os.getenv("SEND_EMAILS", "false") == "false":
        print("Fake sending an email!")
        return

    msg = MIMEMultipart()
    msg['From'] = send_from
    msg['To'] = send_to if isinstance(send_to, str) else ', '.join(send_to)  # Handle the two types
    if cc:
        msg["Cc"] = cc if isinstance(cc, str) else ', '.join(cc)  # Handle the two types
    if reply_to:
        msg["Reply-To"] = reply_to if isinstance(reply_to, str) else ', '.join(reply_to)
    msg['Date'] = formatdate(localtime=True)
    msg['Subject'] = subject

    msg.attach(MIMEText(text))

    # Build envelope recipients (must include both TO and CC for SMTP)
    envelope_recipients = [send_to] if isinstance(send_to, str) else list(send_to)
    if cc:
        cc_list = [cc] if isinstance(cc, str) else list(cc)
        envelope_recipients.extend(cc_list)

    smtp = smtplib.SMTP(server, port)
    smtp.sendmail(send_from, envelope_recipients, msg.as_string())
    smtp.close()
