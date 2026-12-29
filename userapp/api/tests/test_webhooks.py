import asyncio
import hashlib
import hmac
from functools import partial

import httpx
import pytest

from userapp.api import webhooks

TEST_ENCRYPTION_KEY = "00" * 32
TEST_URL = "https://127.0.0.1:9/hook"
TEST_TOKEN = "receiver-secret"


@pytest.fixture
def encryption_key(monkeypatch):
    monkeypatch.setenv("WEBHOOK_ENCRYPTION_KEY", TEST_ENCRYPTION_KEY)


class TestWebhookTokens:

    def test_encrypt_round_trip(self, encryption_key):
        encrypted = webhooks.encrypt_token(TEST_TOKEN)
        assert encrypted != TEST_TOKEN
        assert webhooks.decrypt_token(encrypted) == TEST_TOKEN

    def test_encrypt_requires_key(self, monkeypatch):
        monkeypatch.delenv("WEBHOOK_ENCRYPTION_KEY", raising=False)
        with pytest.raises(RuntimeError):
            webhooks.encrypt_token(TEST_TOKEN)

    def test_encrypt_rejects_short_key(self, monkeypatch):
        monkeypatch.setenv("WEBHOOK_ENCRYPTION_KEY", "abcd")
        with pytest.raises(RuntimeError):
            webhooks.encrypt_token(TEST_TOKEN)

    def test_sign_body_matches_github_format(self):
        body = b'{"a": 1}'
        expected = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
        assert webhooks.sign_body("secret", body) == expected


class TestSendWebhook:

    @staticmethod
    def _send(monkeypatch, status_code: int) -> list:
        """Send a webhook to a receiver that answers with status_code, returning the requests it got"""

        received = []

        def _receive(request):
            received.append(request)
            return httpx.Response(status_code)

        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(_receive))
        monkeypatch.setattr(webhooks.httpx, "AsyncClient", client)
        asyncio.run(webhooks.send_webhook(TEST_URL, webhooks.encrypt_token(TEST_TOKEN), b"{}"))
        return received

    def test_delivery_is_signed(self, monkeypatch, encryption_key):
        received = self._send(monkeypatch, 200)
        assert received[0].headers["X-Hub-Signature-256"] == webhooks.sign_body(TEST_TOKEN, b"{}")

    def test_error_response_is_logged(self, monkeypatch, encryption_key, caplog):
        self._send(monkeypatch, 500)
        assert f"Webhook delivery to {TEST_URL} failed" in caplog.text
