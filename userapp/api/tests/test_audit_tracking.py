"""The flush hook in services.audit: every row the API writes outside the group tables is logged,
along with who wrote it (the user, the staff member viewing as them, or the API token)"""
import asyncio
import random

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from userapp.api.tests.conftest import WHITE_IP, _seed_db_url, audit_rows
from userapp.api.tests.fake_data import user_data_f
from userapp.core.models.tables import SubmitNode
from userapp.core.services.audit import REDACTED, AuditedSession
from userapp.db import connect_engine


def _entries(entity: str, entity_id, action: str | None = None) -> list[dict]:
    where = "entity = :e AND entity_id = :i"
    if action is not None:
        where += " AND action = :a"
    return audit_rows(where, e=entity, i=str(entity_id), a=action)


class TestRowsAreTracked:

    def test_user_create_update_delete(self, existing_admin_client, existing_admin_user):
        created = existing_admin_client.post("/users", json=user_data_f(random.randint(0, 10**6))).json()

        [entry] = _entries("users", created['id'], "row_created")
        assert entry['actor_id'] == existing_admin_user['id']
        assert entry['member_user_id'] == created['id'], "Changes to a user's row show on their own log"
        assert entry['details']['values']['netid'] == created['netid']
        assert "created_at" not in entry['details']['values'], "Bookkeeping columns are not logged"

        existing_admin_client.patch(f"/users/{created['id']}", json={"name": "Tracked Rename"})
        [changed] = _entries("users", created['id'], "metadata_changed")
        assert changed['details'] == {"changes": {"name": {"old": created['name'], "new": "Tracked Rename"}}}

        assert existing_admin_client.delete(f"/users/{created['id']}").status_code == 204
        [deleted] = _entries("users", created['id'], "row_deleted")
        assert deleted['details']['values']['name'] == "Tracked Rename", "A deletion keeps the row's last values"
        assert deleted['member_user_id'] is None, "The foreign key cannot point at the deleted user"

    def test_token_secret_is_redacted(self, existing_admin_client):
        token = existing_admin_client.post("/tokens", json={"description": "Audited token"}).json()
        try:
            [entry] = _entries("tokens", token['id'], "row_created")
            assert entry['details']['values']['token'] == REDACTED
            assert token['token'].split(".", 1)[1] not in str(entry['details'])
            assert entry['details']['values']['description'] == "Audited token"
        finally:
            existing_admin_client.delete(f"/tokens/{token['id']}")

    def test_token_permission_delete(self, existing_admin_client):
        token = existing_admin_client.post("/tokens", json={"description": "Permissions"}).json()
        try:
            existing_admin_client.post(f"/tokens/{token['id']}/permissions", json={"route": "/users", "method": "GET"})
            # The API does not return the permission's id, but its creation entry has it
            [created] = audit_rows("entity = 'token_permissions' AND action = 'row_created'")
            permission_id = created['entity_id']
            assert existing_admin_client.delete(f"/tokens/{token['id']}/permissions/{permission_id}").status_code == 204

            [deleted] = _entries("token_permissions", permission_id, "row_deleted")
            assert deleted['details']['values']['route'] == "/users"
        finally:
            existing_admin_client.delete(f"/tokens/{token['id']}")

    def test_submit_node_create_and_delete_show_on_the_group(self, existing_admin_client, group_factory):
        group = group_factory()
        node = existing_admin_client.post(
            "/submit_nodes", json={"name": f"test-submit-{random.randint(0, 10**6)}", "group_id": group['id']},
        ).json()
        existing_admin_client.delete(f"/submit_nodes/{node['id']}")

        assert [e['action'] for e in _entries("submit_nodes", node['id'])] == ["row_created", "row_deleted"]
        assert {e['group_id'] for e in _entries("submit_nodes", node['id'])} == {group['id']}

        history = existing_admin_client.get(f"/groups/{group['id']}/audit_log").json()
        assert {(e['entity'], e['action']) for e in history} >= {("submit_nodes", "row_created"), ("submit_nodes", "row_deleted")}
        existing_admin_client.delete(f"/groups/{group['id']}")

    def test_deleting_a_note_logs_each_link(self, admin_client, filled_out_project):
        project_id = filled_out_project['id']
        note = admin_client.post(
            f"/projects/{project_id}/notes",
            json={"ticket": "TKT1", "note": "Tracked", "users": [u["id"] for u in filled_out_project["users"]]},
        ).json()

        assert admin_client.delete(f"/projects/{project_id}/notes/{note['id']}").status_code == 204

        deleted = audit_rows("entity = 'user_notes' AND action = 'row_deleted'")
        links = {(e['details']['values']['user_id'], e['details']['values']['note_id']) for e in deleted}
        assert links == {(None, note['id'])} | {(u["id"], note['id']) for u in filled_out_project["users"]}

    def test_deleting_a_project_logs_its_notes(self, existing_admin_client, project_factory):
        project = project_factory()
        note = existing_admin_client.post(
            f"/projects/{project['id']}/notes", json={"ticket": "TKT2", "note": "Goes with the project", "users": []},
        ).json()

        assert existing_admin_client.delete(f"/projects/{project['id']}").status_code == 204

        assert _entries("projects", project['id'], "row_deleted")
        assert _entries("notes", note['id'], "row_deleted"), "The project's notes are deleted through the session"

    def test_unchanged_write_logs_nothing(self, existing_admin_client, plain_user_factory):
        created = plain_user_factory(random.randint(0, 10**6))
        response = existing_admin_client.patch(f"/users/{created['id']}", json={"name": created['name']})
        assert response.status_code == 200, response.text
        assert _entries("users", created['id'], "metadata_changed") == []


class TestBulkWritesAreRefused:

    def test_bulk_update_on_a_tracked_table_raises(self):
        """A bulk UPDATE would skip the flush hook, so the session refuses it"""

        async def run():
            engine = await connect_engine(_seed_db_url())
            try:
                async with async_sessionmaker(engine, sync_session_class=AuditedSession)() as session:
                    with pytest.raises(RuntimeError, match="bypass the audit log"):
                        await session.execute(update(SubmitNode).where(SubmitNode.id == -1).values(name="x"))
            finally:
                await engine.dispose()

        asyncio.run(run())


class TestWhoActed:

    def test_api_token_writes_carry_the_token(self, admin_client, token, token_client, plain_user_factory):
        admin_client.post(f"/tokens/{token['id']}/permissions", json={"route": "/users/{user_id}", "method": "PATCH"})
        target = plain_user_factory(random.randint(0, 10**6))

        with token_client(WHITE_IP) as client:
            response = client.patch(f"/users/{target['id']}", json={"name": "Renamed by token"})
        assert response.status_code == 200, response.text

        [entry] = _entries("users", target['id'], "metadata_changed")
        assert entry['actor_id'] is None, "A token is not a user"
        assert entry['details']['token_id'] == token['id']

    def test_logout_is_logged(self, client_as, plain_user_factory):
        user = plain_user_factory(random.randint(0, 10**6))
        assert client_as(user).post("/logout").status_code == 200

        [entry] = audit_rows("action = 'logout' AND actor_id = :u", u=user['id'])
        assert (entry['entity'], entry['entity_id']) == ("users", str(user['id']))

    def test_logout_without_a_login_logs_nothing(self, api_client):
        api_client.post("/logout")
        assert audit_rows("action = 'logout'") == []


class TestImpersonation:

    @pytest.fixture(autouse=True)
    def _enabled(self, monkeypatch):
        monkeypatch.setenv("ALLOW_IMPERSONATE", "true")

    def test_start_writes_and_stop_are_logged(self, admin_client, admin_user, plain_user_factory):
        target = plain_user_factory(random.randint(0, 10**6))

        assert admin_client.post(f"/impersonate/{target['id']}").status_code == 200
        [started] = audit_rows("action = 'impersonation_started'")
        assert started['actor_id'] == admin_user['id']
        assert started['member_user_id'] == target['id']

        # The write is the target's, with the staff member behind it named
        assert admin_client.patch(f"/users/{target['id']}", json={"phone2": "555-0100"}).status_code == 200
        [changed] = _entries("users", target['id'], "metadata_changed")
        assert changed['actor_id'] == target['id']
        assert changed['details']['impersonator_id'] == admin_user['id']

        assert admin_client.post("/impersonate/stop").status_code == 200
        [stopped] = audit_rows("action = 'impersonation_stopped'")
        assert stopped['actor_id'] == admin_user['id']
        assert stopped['member_user_id'] == target['id']
