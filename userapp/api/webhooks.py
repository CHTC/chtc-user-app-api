#
# Webhooks push the result of a mutating request to the URLs admins register for that route
# and method (see userapp/api/routes/webhooks.py).
#
# A delivery is a JSON POST of {"method", "route", "path", "data"}. data is the object
# after the request, or for a DELETE as it was before. It is taken from the response body unless
# the route records it with set_webhook_data. When the webhook has a token the
# body is signed with it the way GitHub signs webhooks: X-Hub-Signature-256: sha256=<hex HMAC>.
#
# Deliveries run after the transaction commits and the response is sent. Nobody waits on them
# and a failed delivery is only logged.
#
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
from typing import Optional

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel
from sqlalchemy import select
from starlette.background import BackgroundTasks
from starlette.requests import Request
from starlette.responses import Response

from userapp.api.util import route_path
from userapp.core.models.enum import HttpRequestMethodEnum
from userapp.core.models.tables import Webhook
from userapp.db import get_async_session

logger = logging.getLogger(__name__)

WEBHOOK_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Webhooks can't be registered on these: POST /tokens returns the plaintext API token
BLOCKED_ROUTE_PREFIXES = ("/tokens", "/webhooks")

NONCE_SIZE = 12


def _encryption_key() -> bytes:
    """The AES-256 key for webhook tokens: WEBHOOK_ENCRYPTION_KEY as 64 hex characters"""

    key = os.environ.get("WEBHOOK_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("WEBHOOK_ENCRYPTION_KEY is not set")

    try:
        key_bytes = bytes.fromhex(key)
    except ValueError:
        key_bytes = b""
    if len(key_bytes) != 32:
        raise RuntimeError("WEBHOOK_ENCRYPTION_KEY must be 64 hex characters (32 bytes)")

    return key_bytes


def encrypt_token(token: str) -> str:
    """Encrypt a webhook token with AES-256-GCM, returned as base64 of nonce + ciphertext"""

    nonce = secrets.token_bytes(NONCE_SIZE)
    ciphertext = AESGCM(_encryption_key()).encrypt(nonce, token.encode(), None)
    return base64.b64encode(nonce + ciphertext).decode()


def decrypt_token(encrypted_token: str) -> str:
    """Reverse encrypt_token"""

    blob = base64.b64decode(encrypted_token)
    return AESGCM(_encryption_key()).decrypt(blob[:NONCE_SIZE], blob[NONCE_SIZE:], None).decode()


def sign_body(token: str, body: bytes) -> str:
    """The X-Hub-Signature-256 header value for body"""

    return "sha256=" + hmac.new(token.encode(), body, hashlib.sha256).hexdigest()


def set_webhook_data(request: Request, schema: type[BaseModel], item) -> None:
    """Record the object to send to webhooks on routes whose response body isn't the object:
    DELETE routes, before deleting it, and routes that only return a message.
    A webhook must never fail the request, so an item that doesn't fit the schema is only logged."""

    try:
        request.state.webhook_data = schema.model_validate(item).model_dump(mode="json")
    except Exception:
        logger.warning(f"Could not record webhook data for {request.method} {request.url.path}", exc_info=True)


async def send_webhook(url: str, encrypted_token: Optional[str], body: bytes) -> None:
    """POST one delivery. Failures are logged and dropped."""

    try:
        headers = {"Content-Type": "application/json"}
        if encrypted_token:
            headers["X-Hub-Signature-256"] = sign_body(decrypt_token(encrypted_token), body)

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, content=body, headers=headers)
            response.raise_for_status()
    except Exception:
        logger.warning(f"Webhook delivery to {url} failed", exc_info=True)


async def _replay(body: bytes):
    yield body


async def attach_webhooks(request: Request, response: Response) -> Response:
    """Add deliveries for the webhooks registered on this request's route to the response's
    background tasks. Called by a middleware that runs after the db session commits."""

    if request.method not in WEBHOOK_METHODS or response.status_code >= 400:
        return response

    route = request.scope.get("route")
    if route is None:
        return response
    path = route_path(request.app.routes, route)

    try:
        async with get_async_session(request)() as session:
            webhooks = (await session.execute(
                select(Webhook).where(
                    Webhook.method == HttpRequestMethodEnum(request.method),
                    Webhook.route == path
                )
            )).scalars().all()
    except Exception:
        # The request's changes are already committed, so don't turn this into an error response
        logger.warning(f"Could not look up webhooks for {request.method} {path}", exc_info=True)
        return response

    if not webhooks:
        return response

    if request.method == "DELETE" or hasattr(request.state, "webhook_data"):
        data = getattr(request.state, "webhook_data", None)
    else:
        # Read the body to send it on, then put it back for the client
        response_body = b"".join([chunk async for chunk in response.body_iterator])
        response.body_iterator = _replay(response_body)
        try:
            data = json.loads(response_body) if response_body else None
        except ValueError:
            data = None

    body = json.dumps({
        "method": request.method,
        "route": path,
        "path": request.url.path,
        "data": data,
    }).encode()

    tasks = BackgroundTasks()
    for webhook in webhooks:
        tasks.add_task(send_webhook, webhook.url, webhook.token, body)
    response.background = tasks

    return response
