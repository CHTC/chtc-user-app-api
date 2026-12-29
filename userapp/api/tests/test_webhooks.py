import asyncio
import hashlib
import hmac
import json
import random
from functools import partial

import httpx
import pytest
from httpx import Client

from userapp.api import webhooks

TEST_ENCRYPTION_KEY = "00" * 32
# Nothing listens here, deliveries in these tests are captured before they are sent
TEST_URL = "https://127.0.0.1:9/hook"
TEST_TOKEN = "receiver-secret"


@pytest.fixture
def encryption_key(monkeypatch):
    monkeypatch.setenv("WEBHOOK_ENCRYPTION_KEY", TEST_ENCRYPTION_KEY)


@pytest.fixture
def deliveries(monkeypatch) -> list:
    """Capture deliveries instead of sending them"""

    sent = []

    async def _capture(url, encrypted_token, body):
        sent.append({"url": url, "encrypted_token": encrypted_token, "body": json.loads(body), "raw_body": body})

    monkeypatch.setattr(webhooks, "send_webhook", _capture)
    return sent


@pytest.fixture
def webhook_factory(existing_admin_client: Client, encryption_key):
    """Create webhooks on demand, deleting them after the test so they don't fire in other tests"""

    created = []

    def _create(method: str, route: str, **kwargs) -> dict:
        r = existing_admin_client.post("/webhooks", json={
            "method": method,
            "route": route,
            "url": f"{TEST_URL}/{random.randint(1, 10000000)}",
            "token": TEST_TOKEN,
            **kwargs
        })
        assert r.status_code == 201, f"Creating a webhook should return a 201 status code, instead got {r.text}"
        created.append(r.json())
        return r.json()

    yield _create

    for webhook in created:
        existing_admin_client.delete(f"/webhooks/{webhook['id']}")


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


class TestWebhookRoutes:

    def test_create_webhook_non_admin(self, nonadmin_client: Client):
        r = nonadmin_client.post("/webhooks", json={"method": "POST", "route": "/groups", "url": TEST_URL, "token": TEST_TOKEN})
        assert r.status_code == 403

    def test_create_webhook_hides_token(self, webhook_factory):
        webhook = webhook_factory("POST", "/groups", description="Test Webhook")
        assert webhook["route"] == "/groups"
        assert webhook["method"] == "POST"
        assert webhook["description"] == "Test Webhook"
        assert "token" not in webhook

    def test_create_webhook_stores_token_encrypted(self, existing_admin_client: Client, webhook_factory, deliveries):
        webhook_factory("POST", "/groups")

        r = existing_admin_client.post("/groups", json={"name": f"Test_Group_{random.randint(1, 10000000)}"})
        assert r.status_code == 201
        existing_admin_client.delete(f"/groups/{r.json()['id']}")

        encrypted_token = deliveries[0]["encrypted_token"]
        assert encrypted_token != TEST_TOKEN
        assert webhooks.decrypt_token(encrypted_token) == TEST_TOKEN

    def test_create_webhook_rejects_get(self, existing_admin_client: Client, encryption_key):
        r = existing_admin_client.post("/webhooks", json={"method": "GET", "route": "/groups", "url": TEST_URL, "token": TEST_TOKEN})
        assert r.status_code == 400

    def test_create_webhook_rejects_unknown_route(self, existing_admin_client: Client, encryption_key):
        r = existing_admin_client.post("/webhooks", json={"method": "POST", "route": "/does-not-exist", "url": TEST_URL, "token": TEST_TOKEN})
        assert r.status_code == 400

    @pytest.mark.parametrize("route", ["/tokens", "/webhooks", "/logout"])
    def test_create_webhook_rejects_blocked_routes(self, existing_admin_client: Client, encryption_key, route):
        r = existing_admin_client.post("/webhooks", json={"method": "POST", "route": route, "url": TEST_URL, "token": TEST_TOKEN})
        assert r.status_code == 400

    def test_get_webhooks(self, existing_admin_client: Client, webhook_factory):
        webhook = webhook_factory("POST", "/groups")

        r = existing_admin_client.get("/webhooks")
        assert r.status_code == 200
        assert webhook["id"] in [w["id"] for w in r.json()]

        r = existing_admin_client.get(f"/webhooks/{webhook['id']}")
        assert r.status_code == 200
        assert r.json()["url"] == webhook["url"]

    def test_http_url_is_rejected(self, existing_admin_client: Client):
        r = existing_admin_client.post("/webhooks", json={"method": "POST", "route": "/groups", "url": "http://example.com/hook", "token": TEST_TOKEN})
        assert r.status_code == 422
        assert "https" in r.json()["detail"][0]["msg"]

    @pytest.mark.parametrize("token", [{}, {"token": None}, {"token": ""}])
    def test_token_is_required(self, existing_admin_client: Client, encryption_key, token: dict):
        r = existing_admin_client.post("/webhooks", json={"method": "POST", "route": "/groups", "url": TEST_URL, **token})
        assert r.status_code == 422
        assert r.json()["detail"][0]["loc"][-1] == "token"

    def test_create_webhook_without_encryption_key(self, existing_admin_client: Client, monkeypatch):
        monkeypatch.delenv("WEBHOOK_ENCRYPTION_KEY", raising=False)
        url = f"{TEST_URL}/{random.randint(1, 10000000)}"

        r = existing_admin_client.post("/webhooks", json={"method": "POST", "route": "/groups", "url": url, "token": TEST_TOKEN})
        assert r.status_code == 500
        assert r.json()["detail"] == "WEBHOOK_ENCRYPTION_KEY is not set"

        assert existing_admin_client.get("/webhooks", params={"url": f"eq.{url}"}).json() == []

    def test_delete_webhook(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict):
        webhook = webhook_factory("PUT", "/groups/{group_id}")

        assert existing_admin_client.delete(f"/webhooks/{webhook['id']}").status_code == 204
        assert existing_admin_client.get(f"/webhooks/{webhook['id']}").status_code == 404
        assert existing_admin_client.delete(f"/webhooks/{webhook['id']}").status_code == 404

        r = existing_admin_client.put(f"/groups/{group['id']}", json={"name": f"{group['name']}_renamed"})
        assert r.status_code == 200
        assert deliveries == []

    def test_read_and_delete_webhook_non_admin(self, existing_admin_client: Client, nonadmin_client: Client, webhook_factory):
        webhook = webhook_factory("POST", "/groups")

        assert nonadmin_client.get("/webhooks").status_code == 403
        assert nonadmin_client.get(f"/webhooks/{webhook['id']}").status_code == 403
        assert nonadmin_client.delete(f"/webhooks/{webhook['id']}").status_code == 403
        assert existing_admin_client.get(f"/webhooks/{webhook['id']}").status_code == 200

    def test_webhook_outlives_its_creator(self, existing_admin_client: Client, admin_client: Client, admin_user: dict, encryption_key):
        r = admin_client.post("/webhooks", json={"method": "POST", "route": "/groups", "url": TEST_URL, "token": TEST_TOKEN})
        assert r.status_code == 201, r.text
        webhook = r.json()
        assert webhook["created_by"] == admin_user["id"]

        assert existing_admin_client.delete(f"/users/{admin_user['id']}").status_code == 204

        r = existing_admin_client.get(f"/webhooks/{webhook['id']}")
        existing_admin_client.delete(f"/webhooks/{webhook['id']}")
        assert r.status_code == 200
        assert r.json() == {**webhook, "created_by": None}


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


class TestWebhookDelivery:

    def test_post_sends_response_body(self, existing_admin_client: Client, webhook_factory, deliveries):
        webhook = webhook_factory("POST", "/groups")

        r = existing_admin_client.post("/groups", json={"name": f"Test_Group_{random.randint(1, 10000000)}"})
        assert r.status_code == 201
        group = r.json()
        existing_admin_client.delete(f"/groups/{group['id']}")

        assert len(deliveries) == 1
        assert deliveries[0]["url"] == webhook["url"]
        assert deliveries[0]["body"] == {
            "method": "POST",
            "route": "/groups",
            "path": "/groups",
            "data": group,
        }

    def test_put_sends_post_mutation_object(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict):
        webhook_factory("PUT", "/groups/{group_id}")

        r = existing_admin_client.put(f"/groups/{group['id']}", json={"name": f"{group['name']}_renamed"})
        assert r.status_code == 200

        assert len(deliveries) == 1
        assert deliveries[0]["body"]["route"] == "/groups/{group_id}"
        assert deliveries[0]["body"]["path"] == f"/groups/{group['id']}"
        assert deliveries[0]["body"]["data"]["name"] == f"{group['name']}_renamed"

    def test_delete_sends_pre_delete_object(self, existing_admin_client: Client, webhook_factory, deliveries, group_factory):
        webhook_factory("DELETE", "/groups/{group_id}")
        group = group_factory()

        r = existing_admin_client.delete(f"/groups/{group['id']}")
        assert r.status_code == 204

        assert len(deliveries) == 1
        assert deliveries[0]["body"]["method"] == "DELETE"
        assert deliveries[0]["body"]["data"] == group

    def test_add_user_to_group_sends_membership(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict, user: dict):
        """The response stays a message, the webhook gets the new membership"""

        webhook_factory("POST", "/groups/{group_id}/users")

        r = existing_admin_client.post(f"/groups/{group['id']}/users", json={"user_id": user["id"]})
        assert r.status_code == 201
        assert r.json() == {"message": "Users added to group successfully"}

        group_users = existing_admin_client.get(f"/groups/{group['id']}/users").json()
        assert len(deliveries) == 1
        assert deliveries[0]["body"]["data"] == next(u for u in group_users if u["user_id"] == user["id"])

    def test_add_user_to_project_sends_membership(self, existing_admin_client: Client, webhook_factory, deliveries, project_factory, user: dict):
        """The response stays a message, the webhook gets the new membership"""

        webhook_factory("POST", "/projects/{project_id}/users")
        project = project_factory()

        r = existing_admin_client.post(f"/projects/{project['id']}/users", json={
            "user_id": user["id"],
            "is_primary": False,
            "role": "MEMBER"
        })
        assert r.status_code == 201
        assert r.json() == {"message": f"User {user['id']} added to project {project['id']}"}

        project_users = existing_admin_client.get(f"/projects/{project['id']}/users").json()
        assert len(deliveries) == 1
        assert deliveries[0]["body"]["data"] == next(u for u in project_users if u["id"] == user["id"])

    def test_remove_user_from_group_sends_membership(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict, user: dict):
        webhook_factory("DELETE", "/groups/{group_id}/users/{user_id}")
        r = existing_admin_client.post(f"/groups/{group['id']}/users", json={"user_id": user["id"]})
        assert r.status_code == 201
        group_users = existing_admin_client.get(f"/groups/{group['id']}/users").json()
        membership = next(u for u in group_users if u["user_id"] == user["id"])

        r = existing_admin_client.delete(f"/groups/{group['id']}/users/{user['id']}")
        assert r.status_code == 204

        assert len(deliveries) == 1
        assert deliveries[0]["body"]["data"] == membership

    def test_remove_user_from_project_sends_membership(self, existing_admin_client: Client, webhook_factory, deliveries, project_factory, user: dict):
        """The user is in another project too, so this also checks the right membership is sent"""

        webhook_factory("DELETE", "/projects/{project_id}/users/{user_id}")
        project = project_factory()
        r = existing_admin_client.post(f"/projects/{project['id']}/users", json={
            "user_id": user["id"],
            "is_primary": False,
            "role": "MEMBER"
        })
        assert r.status_code == 201, r.text
        project_users = existing_admin_client.get(f"/projects/{project['id']}/users").json()
        membership = next(u for u in project_users if u["id"] == user["id"])

        r = existing_admin_client.delete(f"/projects/{project['id']}/users/{user['id']}")
        assert r.status_code == 204

        assert len(deliveries) == 1
        assert deliveries[0]["body"]["data"] == membership
        assert deliveries[0]["body"]["data"]["project_id"] == project["id"]

    def test_delete_note_sends_note(self, existing_admin_client: Client, webhook_factory, deliveries, filled_out_project: dict):
        webhook_factory("DELETE", "/projects/{project_id}/notes/{note_id}")
        r = existing_admin_client.post(f"/projects/{filled_out_project['id']}/notes", json={
            "note": "Webhook note",
            "ticket": "12345",
            "users": [filled_out_project['users'][0]['id']]
        })
        assert r.status_code == 201, r.text
        note = existing_admin_client.get(f"/projects/{filled_out_project['id']}/notes/{r.json()['id']}").json()

        r = existing_admin_client.delete(f"/projects/{filled_out_project['id']}/notes/{note['id']}")
        assert r.status_code == 204

        assert len(deliveries) == 1
        assert deliveries[0]["body"]["data"] == note

    @pytest.mark.parametrize("route, path", [
        ("/groups/{group_id}/users/{user_id}", "/groups/999999999/users/999999999"),
        ("/projects/{project_id}/users/{user_id}", "/projects/999999999/users/999999999"),
        ("/projects/{project_id}/notes/{note_id}", "/projects/999999999/notes/999999999"),
    ])
    def test_delete_of_missing_item_does_not_fire(self, existing_admin_client: Client, webhook_factory, deliveries, route: str, path: str):
        webhook_factory("DELETE", route)

        r = existing_admin_client.delete(path)
        assert r.status_code == 404

        assert deliveries == []

    def test_only_registered_method_fires(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict):
        webhook_factory("DELETE", "/groups/{group_id}")

        r = existing_admin_client.put(f"/groups/{group['id']}", json={"name": f"{group['name']}_renamed"})
        assert r.status_code == 200

        assert deliveries == []

    def test_failed_request_does_not_fire(self, existing_admin_client: Client, webhook_factory, deliveries):
        webhook_factory("DELETE", "/groups/{group_id}")

        r = existing_admin_client.delete("/groups/999999999")
        assert r.status_code == 404

        assert deliveries == []

    def test_delivery_failure_is_ignored(self, existing_admin_client: Client, webhook_factory, encryption_key):
        """With nothing listening at the webhook url the request still succeeds"""

        webhook_factory("POST", "/groups")

        r = existing_admin_client.post("/groups", json={"name": f"Test_Group_{random.randint(1, 10000000)}"})
        assert r.status_code == 201
        existing_admin_client.delete(f"/groups/{r.json()['id']}")
