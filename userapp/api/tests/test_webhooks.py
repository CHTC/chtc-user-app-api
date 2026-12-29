import asyncio
import hashlib
import hmac
import json
import random
from functools import partial
from typing import get_args, get_origin

import httpx
import pytest
from fastapi.routing import iter_route_contexts
from httpx import Client
from pydantic import BaseModel

from userapp.api import webhooks
from userapp.api.tests.fake_data import project_data_f, user_data_f, user_form_data_f
from userapp.main import create_app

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


def _delivered(deliveries: list, method: str, path: str):
    """The data of the only delivery, checking it was sent for this request"""

    assert len(deliveries) == 1
    assert deliveries[0]["body"]["method"] == method
    assert deliveries[0]["body"]["path"] == path
    return deliveries[0]["body"]["data"]


def _get_one(client: Client, path: str, **filters) -> dict:
    """The only item a list endpoint returns for these filters"""

    r = client.get(path, params={k: f"eq.{v}" for k, v in filters.items()})
    assert r.status_code == 200, r.text
    assert len(r.json()) == 1
    return r.json()[0]


class TestWebhookDataMatchesApi:
    """Each route sends the object the API returns for it: after the request, or for a DELETE before it"""

    def test_create_user(self, existing_admin_client: Client, webhook_factory, deliveries, project: dict):
        webhook_factory("POST", "/users")

        r = existing_admin_client.post("/users", json=user_data_f(0, project["id"]))
        assert r.status_code == 201, r.text
        user = existing_admin_client.get(f"/users/{r.json()['id']}").json()
        existing_admin_client.delete(f"/users/{user['id']}")

        assert _delivered(deliveries, "POST", "/users") == user

    def test_update_user(self, existing_admin_client: Client, webhook_factory, deliveries, user: dict):
        webhook_factory("PATCH", "/users/{user_id}")

        r = existing_admin_client.patch(f"/users/{user['id']}", json={"name": "Renamed User", "submit_nodes": []})
        assert r.status_code == 200, r.text

        data = _delivered(deliveries, "PATCH", f"/users/{user['id']}")
        assert data["name"] == "Renamed User"
        assert data == existing_admin_client.get(f"/users/{user['id']}").json()

    def test_delete_user(self, existing_admin_client: Client, webhook_factory, deliveries, user: dict):
        webhook_factory("DELETE", "/users/{user_id}")

        assert existing_admin_client.delete(f"/users/{user['id']}").status_code == 204

        assert _delivered(deliveries, "DELETE", f"/users/{user['id']}") == user

    @pytest.mark.parametrize("route", ["/users/{user_id}/groups/{group_id}", "/groups/{group_id}/users/{user_id}"])
    def test_update_group_membership(self, existing_admin_client: Client, webhook_factory, deliveries, user: dict, route: str):
        webhook_factory("PATCH", route)
        group = _get_one(existing_admin_client, f"/users/{user['id']}/groups")
        path = route.format(user_id=user["id"], group_id=group["group_id"])

        r = existing_admin_client.patch(path, json={"managed_by": "MANIFEST"})
        assert r.status_code == 200, r.text

        data = _delivered(deliveries, "PATCH", path)
        assert data["managed_by"] != group["managed_by"]
        assert data == _get_one(existing_admin_client, f"/users/{user['id']}/groups")

    @pytest.mark.parametrize("route", ["/users/{user_id}/projects/{project_id}", "/projects/{project_id}/users/{user_id}"])
    def test_update_project_membership(self, existing_admin_client: Client, webhook_factory, deliveries, user: dict, route: str):
        webhook_factory("PATCH", route)
        project = _get_one(existing_admin_client, f"/users/{user['id']}/projects")
        path = route.format(user_id=user["id"], project_id=project["project_id"])

        r = existing_admin_client.patch(path, json={"role": "PI"})
        assert r.status_code == 200, r.text

        data = _delivered(deliveries, "PATCH", path)
        assert data["role"] != project["role"]
        assert data == _get_one(existing_admin_client, f"/users/{user['id']}/projects")

    def test_create_project(self, existing_admin_client: Client, webhook_factory, deliveries, existing_admin_user: dict):
        webhook_factory("POST", "/projects")

        r = existing_admin_client.post("/projects", json=project_data_f(staff1=existing_admin_user["id"]))
        assert r.status_code == 201, r.text
        project = existing_admin_client.get(f"/projects/{r.json()['id']}").json()
        existing_admin_client.delete(f"/projects/{project['id']}")

        assert _delivered(deliveries, "POST", "/projects") == project

    def test_update_project(self, existing_admin_client: Client, webhook_factory, deliveries, project: dict):
        webhook_factory("PUT", "/projects/{project_id}")

        r = existing_admin_client.put(f"/projects/{project['id']}", json={"display_name": "Renamed Project"})
        assert r.status_code == 200, r.text

        data = _delivered(deliveries, "PUT", f"/projects/{project['id']}")
        assert data["display_name"] == "Renamed Project"
        assert data == existing_admin_client.get(f"/projects/{project['id']}").json()

    def test_delete_project(self, existing_admin_client: Client, webhook_factory, deliveries, project: dict):
        webhook_factory("DELETE", "/projects/{project_id}")
        before = existing_admin_client.get(f"/projects/{project['id']}").json()

        assert existing_admin_client.delete(f"/projects/{project['id']}").status_code == 204

        assert _delivered(deliveries, "DELETE", f"/projects/{project['id']}") == before

    def test_create_and_update_note(self, existing_admin_client: Client, webhook_factory, deliveries, filled_out_project: dict):
        webhook_factory("POST", "/projects/{project_id}/notes")
        webhook_factory("PUT", "/projects/{project_id}/notes/{note_id}")
        notes_path = f"/projects/{filled_out_project['id']}/notes"
        first_user, second_user = [u["id"] for u in filled_out_project["users"]]

        r = existing_admin_client.post(notes_path, json={"note": "Created", "ticket": "12345", "users": [first_user]})
        assert r.status_code == 201, r.text
        note_path = f"{notes_path}/{r.json()['id']}"
        assert _delivered(deliveries, "POST", notes_path) == existing_admin_client.get(note_path).json()

        deliveries.clear()
        r = existing_admin_client.put(note_path, json={"note": "Updated", "ticket": "12345", "users": [second_user]})
        assert r.status_code == 200, r.text
        data = _delivered(deliveries, "PUT", note_path)
        assert data["note"] == "Updated"
        assert data == existing_admin_client.get(note_path).json()

    def test_create_update_and_delete_submit_node(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict):
        webhook_factory("POST", "/submit_nodes")
        webhook_factory("PUT", "/submit_nodes/{submit_node_id}")
        webhook_factory("DELETE", "/submit_nodes/{submit_node_id}")
        name = f"test-submit-{random.randint(1, 10000000)}"

        r = existing_admin_client.post("/submit_nodes", json={"name": name, "group_id": group["id"]})
        assert r.status_code == 201, r.text
        submit_node_id = r.json()["id"]
        path = f"/submit_nodes/{submit_node_id}"
        assert _delivered(deliveries, "POST", "/submit_nodes") == _get_one(existing_admin_client, "/submit_nodes", id=submit_node_id)

        deliveries.clear()
        r = existing_admin_client.put(path, json={"name": f"{name}-renamed", "group_id": group["id"]})
        assert r.status_code == 200, r.text
        submit_node = _get_one(existing_admin_client, "/submit_nodes", id=submit_node_id)
        assert submit_node["name"] == f"{name}-renamed"
        assert _delivered(deliveries, "PUT", path) == submit_node

        deliveries.clear()
        assert existing_admin_client.delete(path).status_code == 204
        assert _delivered(deliveries, "DELETE", path) == submit_node

    def test_create_and_update_user_application(self, existing_admin_client: Client, nonadmin_client: Client, webhook_factory, deliveries, user: dict):
        webhook_factory("POST", "/forms/user-applications")
        webhook_factory("PATCH", "/forms/user-applications/{form_id}")
        existing_admin_client.patch(f"/users/{user['id']}", json={"active": False})

        r = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert r.status_code == 201, r.text
        form_id = r.json()["id"]
        assert _delivered(deliveries, "POST", "/forms/user-applications") == \
            _get_one(existing_admin_client, "/forms/user-applications", id=form_id)

        deliveries.clear()
        r = existing_admin_client.patch(f"/forms/user-applications/{form_id}", json={"status": "DENIED"})
        assert r.status_code == 200, r.text
        data = _delivered(deliveries, "PATCH", f"/forms/user-applications/{form_id}")
        assert data["status"] == "DENIED"
        assert data == _get_one(existing_admin_client, "/forms/user-applications", id=form_id)

    @pytest.mark.parametrize("manager", ["manifest", "morgridge-ad"])
    def test_sync_project_users(self, existing_admin_client: Client, webhook_factory, deliveries, project: dict, user: dict, manager: str):
        webhook_factory("PUT", f"/managed/{manager}/projects/{{project_id}}/users")
        path = f"/managed/{manager}/projects/{project['id']}/users"

        r = existing_admin_client.put(path, json=[{"user_id": user["id"], "is_primary": False}])
        assert r.status_code == 200, r.text
        assert _delivered(deliveries, "PUT", path) == [_get_one(existing_admin_client, f"/projects/{project['id']}/users")]

        deliveries.clear()
        assert existing_admin_client.put(path, json=[]).status_code == 200
        assert _delivered(deliveries, "PUT", path) == []

    @pytest.mark.parametrize("manager", ["manifest", "morgridge-ad"])
    def test_sync_group_users(self, existing_admin_client: Client, webhook_factory, deliveries, group: dict, user: dict, manager: str):
        webhook_factory("PUT", f"/managed/{manager}/groups/{{group_id}}/users")
        path = f"/managed/{manager}/groups/{group['id']}/users"

        r = existing_admin_client.put(path, json=[{"user_id": user["id"]}])
        assert r.status_code == 200, r.text
        assert _delivered(deliveries, "PUT", path) == \
            [_get_one(existing_admin_client, f"/users/{user['id']}/groups", group_id=group["id"])]

        deliveries.clear()
        assert existing_admin_client.put(path, json=[]).status_code == 200
        assert _delivered(deliveries, "PUT", path) == []

    def test_post_me(self, existing_admin_client: Client, webhook_factory, deliveries):
        webhook_factory("POST", "/me")

        assert existing_admin_client.post("/me").status_code == 200

        assert _delivered(deliveries, "POST", "/me") == existing_admin_client.get("/me").json()


class TestWebhookRouteCoverage:

    @staticmethod
    def _sends_object(method: str, route) -> bool:
        """The route records an object for webhooks, or its response is one. A DELETE always has to
        record it, its response is never sent."""

        if "set_webhook_data" in route.endpoint.__code__.co_names:
            return True
        if method == "DELETE":
            return False
        model = route.response_model
        if get_origin(model) is list:
            model = get_args(model)[0]
        return isinstance(model, type) and issubclass(model, BaseModel)

    def test_every_route_sends_an_object(self):
        """A route that deletes or only returns a message has to call set_webhook_data"""

        routes = {
            (method, rc.path): rc.original_route
            for rc in iter_route_contexts(create_app().routes)
            for method in webhooks.WEBHOOK_METHODS & set(rc.methods or [])
            if not rc.path.startswith(webhooks.BLOCKED_ROUTE_PREFIXES)
        }
        assert ("POST", "/groups") in routes

        missing = [key for key, route in routes.items() if not self._sends_object(key[0], route)]
        assert missing == []
