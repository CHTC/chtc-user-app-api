from fastapi import APIRouter, Depends, HTTPException
from starlette.requests import Request
from starlette.responses import Response

from userapp.db import session_generator
from userapp.query_parser import get_filter_query_params
from userapp.api.routes.security import check_is_admin, get_user_from_cookie
from userapp.api.util import list_endpoint, delete_one_endpoint, get_one_endpoint, create_one_endpoint, \
    route_method_lookup
from userapp.api.webhooks import WEBHOOK_METHODS, BLOCKED_ROUTE_PREFIXES, encrypt_token
from userapp.core.schemas.webhooks import WebhookGet, WebhookPost, WebhookTableSchema
from userapp.core.models.tables import Webhook

router = APIRouter(
    prefix="/webhooks",
    tags=["Webhook"],
    dependencies=[Depends(check_is_admin)],
    responses={
        404: {
            "description": "Not found"
        }
    }
)

@router.get("")
async def get_webhooks(response: Response, page: int = 0, page_size: int = 100, filter_query_params=Depends(get_filter_query_params), session=Depends(session_generator)) -> list[WebhookGet]:
    return await list_endpoint(session, Webhook, response, filter_query_params, page, page_size)


@router.get("/{webhook_id}")
async def get_webhook(webhook_id: int, session=Depends(session_generator)) -> WebhookGet:
    return await get_one_endpoint(session, Webhook, webhook_id)


@router.delete("/{webhook_id}", status_code=204)
async def delete_webhook(webhook_id: int, session=Depends(session_generator)) -> None:
    await delete_one_endpoint(session, Webhook, webhook_id)


@router.post("", status_code=201)
async def create_webhook(request: Request, webhook: WebhookPost, session=Depends(session_generator), user_token=Depends(get_user_from_cookie)) -> WebhookGet:

    if webhook.method.value not in WEBHOOK_METHODS:
        raise HTTPException(status_code=400, detail=f"Webhooks are only sent for {', '.join(sorted(WEBHOOK_METHODS))} requests")

    if webhook.route.startswith(BLOCKED_ROUTE_PREFIXES):
        raise HTTPException(status_code=400, detail=f"Webhooks can't be registered on {' or '.join(BLOCKED_ROUTE_PREFIXES)} routes")

    # Check that the route exists for the webhook
    if route_method_lookup(request.app.routes, webhook.route, webhook.method.value) is False:
        raise HTTPException(status_code=400, detail=f"Route {webhook.route} with method {webhook.method.value} does not exist")

    try:
        encrypted_token = encrypt_token(webhook.token) if webhook.token else None
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    db_webhook = WebhookTableSchema(
        **webhook.model_dump(exclude={"url", "token"}),
        url=str(webhook.url),
        token=encrypted_token,
        created_by=user_token.user_id if user_token else None
    )

    return await create_one_endpoint(session, Webhook, db_webhook)
