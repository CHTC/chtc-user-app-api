import random
from typing import Callable, Generator, Any
from unittest.mock import AsyncMock

import pytest
from httpx import Client
from starlette.testclient import TestClient
from userapp.api.routes import forms as forms_routes
from userapp.api.tests.conftest import audit_rows
from userapp.core.models.enum import FormStatusEnum, FormTypeEnum
from userapp.api.tests.fake_data import user_form_data_f, user_form_approval_data_f
from userapp.api.tests.conftest import _make_auth_client


def create_submit_node(admin_client: Client) -> dict:
    """Creates a submit node along with the group it depends on for assignment."""

    group_response = admin_client.post(
        "/groups",
        json={"display_name": f"Test Group {random.randint(1, 10000000)}"},
    )
    assert group_response.status_code == 201, (
        f"POST /groups should return 201, got {group_response.status_code}: {group_response.text}"
    )
    group = group_response.json()

    response = admin_client.post(
        "/submit_nodes",
        json={"name": f"form-submit-node-{random.randint(0, 10**6)}", "group_id": group["id"]},
    )
    assert response.status_code == 201, (
        f"POST /submit_nodes should return 201, got {response.status_code}: {response.text}"
    )
    return response.json()


class TestUserFormPost:

    def test_user_can_create_form(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """Non-admin users should be able to submit a user form."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())

        assert response.status_code == 201, (
            f"Authenticated POST /forms/user-applications should return 201, got {response.status_code}: {response.text}"
        )

    def test_create_returns_pending_status(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """A newly submitted form should default to PENDING status."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())

        assert response.status_code == 201
        assert response.json()["status"] == "PENDING", (
            f"New form status should default to PENDING, got '{response.json()['status']}'"
        )

    def test_create_accepts_named_pi(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """A user form can be submitted with PI name/email instead of a PI id."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        payload = user_form_data_f()
        response = nonadmin_client.post("/forms/user-applications", json=payload)

        assert response.status_code == 201, (
            f"POST /forms/user-applications with pi_name/pi_email should return 201, got {response.status_code}: {response.text}"
        )
        response_json = response.json()
        assert response_json["pi_id"] is None
        assert response_json["pi_name"] == payload["pi_name"]
        assert response_json["pi_email"] == payload["pi_email"]

    def test_create_errors_on_invalid_email(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """A user form can be submitted with PI name/email instead of a PI id."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        payload = user_form_data_f()
        payload["pi_email"] = "Not a valid email address"
        response = nonadmin_client.post("/forms/user-applications", json=payload)

        assert response.status_code == 422, (
            f"POST /forms/user-applications with invalid pi_email should return 422, got {response.status_code}: {response.text}"
        )

    def test_create_accepts_pi_id(self, user: dict, nonadmin_client: Client, admin_client: Client, user_factory, project_factory):
        """A user form can be submitted with an existing PI id and no PI name/email."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        project = project_factory()
        pi_user = user_factory(1, project_id=project["id"])
        payload = user_form_data_f()
        payload["pi_id"] = pi_user["id"]
        payload["pi_name"] = None
        payload["pi_email"] = None

        response = nonadmin_client.post("/forms/user-applications", json=payload)

        assert response.status_code == 201, (
            f"POST /forms/user-applications with pi_id should return 201, got {response.status_code}: {response.text}"
        )
        response_json = response.json()
        assert response_json["pi_id"] == pi_user["id"]
        assert response_json["pi_name"] is None
        assert response_json["pi_email"] is None

    def test_create_rejects_missing_pi_email(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """A user form should fail validation when only pi_name is provided."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        payload = user_form_data_f()
        payload["pi_email"] = None

        response = nonadmin_client.post("/forms/user-applications", json=payload)

        assert response.status_code == 422, (
            f"POST /forms/user-applications with pi_name but no pi_email should return 422, got {response.status_code}: {response.text}"
        )

    def test_create_rejects_mixed_pi_fields(self, user: dict, nonadmin_client: Client, admin_client: Client, user_factory, project_factory):
        """A user form should fail validation when both pi_id and pi_name/pi_email are provided."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        project = project_factory()
        pi_user = user_factory(2, project_id=project["id"])
        payload = user_form_data_f()
        payload["pi_id"] = pi_user["id"]

        response = nonadmin_client.post("/forms/user-applications", json=payload)

        assert response.status_code == 422, (
            f"POST /forms/user-applications with both pi_id and pi_name/pi_email should return 422, got {response.status_code}: {response.text}"
        )

    def test_create_rejects_unknown_pi_id(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """A user form should return 400 when pi_id does not refer to an existing user."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        payload = user_form_data_f()
        payload["pi_id"] = 999999999
        payload["pi_name"] = None
        payload["pi_email"] = None

        response = nonadmin_client.post("/forms/user-applications", json=payload)

        assert response.status_code == 400, (
            f"POST /forms/user-applications with nonexistent pi_id should return 400, got {response.status_code}: {response.text}"
        )

    def test_create_rejects_missing_required_fields(self, user: dict, nonadmin_client: Client, admin_client: Client, user_factory, project_factory):

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        user_form = user_form_data_f()
        user_form['how_chtc_can_help'] = None

        response = nonadmin_client.post("/forms/user-applications", json=user_form)

        assert response.status_code != 201, (
            f"Authenticated POST /forms/user-applications shouldn't return 201, got {response.status_code}: {response.text}"
        )

    def test_user_cant_submit_if_pending(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """A newly submitted form should default to PENDING status."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())

        assert response.status_code == 201
        assert response.json()["status"] == "PENDING", (
            f"New form status should default to PENDING, got '{response.json()['status']}'"
        )

        response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert response.status_code == 422, ("User cannot submit another form with a application pending")


class TestFormGet:

    def test_nonadmin_cannot_get_forms(self, nonadmin_client: Client):
        """A non-admin should not be able to list all forms."""

        response = nonadmin_client.get("/forms")

        assert response.status_code == 403, (
            f"GET /forms as non-admin should return 403, got {response.status_code}: {response.text}"
        )

    def test_admin_can_list_forms(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """Admins should be able to list forms."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        created_form = create_response.json()

        response = admin_client.get("/forms")

        assert response.status_code == 200, (
            f"GET /forms should return 200, got {response.status_code}: {response.text}"
        )
        response_json = response.json()
        assert len(response_json) >= 1
        assert any(form["id"] == created_form["id"] and form["status"] == "PENDING" for form in response_json), (
            f"GET /forms should include the created form {created_form['id']}, got {response_json}"
        )

    def test_admin_can_get_user_applications(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """Admins should be able to list user applications with user info."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        created_form = create_response.json()

        response = admin_client.get("/forms/user-applications")

        assert response.status_code == 200, (
            f"GET /forms/user-applications should return 200, got {response.status_code}: {response.text}"
        )
        response_json = response.json()
        assert len(response_json) >= 1
        matching_form = next((form for form in response_json if form["id"] == created_form["id"]), None)
        assert matching_form is not None, (
            f"GET /forms/user-applications should include the created form {created_form['id']}, got {response_json}"
        )
        assert matching_form["created_by"]["id"] is not None
        assert matching_form["pi_name"] == "John Doe"

    @pytest.mark.parametrize("column, user_field", [
        ("created_by_name", "name"),
        ("created_by_netid", "netid"),
        ("created_by_email1", "email1"),
    ])
    def test_admin_can_filter_user_applications_by_requester(
        self, column: str, user_field: str, user: dict, nonadmin_client: Client, admin_client: Client
    ):
        """Admins should be able to filter user applications on the requester's name, netid and email1."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        created_form = create_response.json()

        response = admin_client.get("/forms/user-applications", params={column: f"ilike.{user[user_field]}"})

        assert response.status_code == 200, (
            f"GET /forms/user-applications?{column}=ilike.<value> should return 200, got {response.status_code}: {response.text}"
        )
        response_json = response.json()
        assert any(form["id"] == created_form["id"] for form in response_json), (
            f"Filtering on {column} should include the created form {created_form['id']}, got {response_json}"
        )

        # Test users share names, but netid and email1 are unique per user
        if user_field != "name":
            assert all(form["created_by"]["id"] == user["id"] for form in response_json), (
                f"Filtering on {column} should only return forms created by user {user['id']}, got {response_json}"
            )

    def test_admin_can_search_user_applications_by_requester(
        self, user: dict, nonadmin_client: Client, admin_client: Client
    ):
        """An or= search across the requester columns should match a partial netid and skip the PI name."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        created_form = create_response.json()

        def search(value: str) -> list[dict]:
            response = admin_client.get(
                "/forms/user-applications",
                params={"or": f"(created_by_name.ilike.{value},created_by_netid.ilike.{value},created_by_email1.ilike.{value})"},
            )
            assert response.status_code == 200, (
                f"GET /forms/user-applications with an or= requester search should return 200, got {response.status_code}: {response.text}"
            )
            return response.json()

        partial_netid = user["netid"][2:-1]
        assert any(form["id"] == created_form["id"] for form in search(partial_netid)), (
            f"Searching for a partial netid ({partial_netid}) should include the created form {created_form['id']}"
        )

        # The PI name is on the form but is not a requester field
        assert all(form["id"] != created_form["id"] for form in search("John Doe")), (
            "Searching for the PI name should not match on the requester columns"
        )

class TestUserFormPatch:

    def test_patch_updates_only_updated_by(
        self,
        nonadmin_client: Client,
        admin_client: Client,
        project_factory,
        user: dict,
        admin_user: dict,
    ):
        """Creating as a non-admin should set both audit users, and admin updates should only change updated_by."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())

        assert create_response.status_code == 201, (
            f"Non-admin POST /forms/user-applications should return 201, got {create_response.status_code}: {create_response.text}"
        )

        created_form = create_response.json()
        form_id = created_form["id"]

        assert created_form["created_by"]["id"] == user["id"], (
            f"Created form created_by.id should be {user['id']}, got {created_form['created_by']['id']}"
        )
        assert created_form["updated_by"]["id"] == user["id"], (
            f"Created form updated_by.id should be {user['id']}, got {created_form['updated_by']['id']}"
        )

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        update_response = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json=user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}]),
        )

        assert update_response.status_code == 200, (
            f"Admin PATCH /forms/user-applications/{form_id} should return 200, got {update_response.status_code}: {update_response.text}"
        )

        updated_form = update_response.json()

        assert updated_form["created_by"]["id"] == user["id"], (
            f"Updated form created_by.id should remain {user['id']}, got {updated_form['created_by']['id']}"
        )
        assert updated_form["updated_by"]["id"] == admin_user["id"], (
            f"Updated form updated_by.id should be {admin_user['id']}, got {updated_form['updated_by']['id']}"
        )

    def test_nonadmin_cannot_patch_form(self, user: dict, nonadmin_client: Client, admin_client: Client):
        """Non-admins cannot patch forms."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        response = nonadmin_client.patch(f"/forms/user-applications/{form_id}", json={"status": "APPROVED"})

        assert response.status_code == 403, (
            f"Non-admin PATCH /forms/user-applications/{form_id} should return 403, got {response.status_code}: {response.text}"
        )

    def test_admin_can_approve_form(self, user: dict, nonadmin_client: Client, admin_client: Client, project_factory):
        """Admins can approve forms."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        update_response = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json=user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}]),
        )

        assert update_response.status_code == 200, (
            f"Admin PATCH /forms/user-applications/{form_id} should return 200, got {update_response.status_code}: {update_response.text}"
        )
        assert update_response.json()["status"] == "APPROVED"

    def test_patch_missing_form_returns_404(self, admin_client: Client):
        """Patch returns 404 for a missing form."""

        response = admin_client.patch("/forms/user-applications/999999999", json={"status": "APPROVED"})

        assert response.status_code == 404, (
            f"PATCH /forms/user-applications/999999999 should return 404, got {response.status_code}: {response.text}"
        )


class TestPreserveExistingData:

    def test_approve_without_preserve_replaces_existing_data(
        self,
        nonadmin_client: Client,
        admin_client: Client,
        project_factory,
        user: dict,
    ):
        """Approving without preserve_existing_data should wipe existing projects/submit-nodes and replace with new ones."""

        # Mark the user innactive
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})
        assert r.status_code == 200, ()

        # Give the user an existing project and submit node via a first approval
        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        original_project = project_factory()
        original_submit_node = create_submit_node(admin_client)

        first_approval = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json={**user_form_approval_data_f(original_project["id"], [{"submit_node_id": original_submit_node["id"]}]), "status": "APPROVED"},
        )
        assert first_approval.status_code == 200

        # Check that the existing data was replaced
        user_post_approval_response = admin_client.get(f"/users/{user['id']}")
        assert user_post_approval_response.status_code == 200, ()
        user_post_approval = user_post_approval_response.json()

        assert user_post_approval["active"]
        # The user's only group memberships now are the approved project's group and the approved submit node's group
        assert {g["group_id"] for g in user_post_approval["groups"]} == {original_project["project_group_id"], original_submit_node["group_id"]}, "User should have exactly the approved groups post approval when preserve_existing_data is False"
        assert user_post_approval["primary_project_id"] == original_project["id"], "The approved project becomes the primary project"
        assert len(user_post_approval["projects"]) == 1, "User should have exactly 1 project post approval when preserve_existing_data is False"
        assert user_post_approval["projects"][0]["project_id"] == original_project["id"], "User's project should be the approved project post approval when preserve_existing_data is False"
        assert len(user_post_approval["submit_nodes"]) == 1, "User should have exactly 1 submit node post approval when preserve_existing_data is False"
        assert user_post_approval["submit_nodes"][0]["name"] == original_submit_node["name"], "User's submit node should be the approved submit node post approval when preserve_existing_data is False"

        # Check the new projects didn't collide with the old somehow
        assert user_post_approval["projects"][0]["project_id"] != user["projects"][0]["project_id"]
        assert user_post_approval["submit_nodes"][0]["name"] != user["submit_nodes"][0]["name"]

    def test_approve_with_preserve_succeeds_without_primary_project(
            self,
            nonadmin_client: Client,
            admin_client: Client,
            project_factory,
            user: dict,
    ):
        """Approving with preserve_existing_data activates a user even if they have no primary project."""

        assert admin_client.patch(f"/users/{user['id']}", json={"active": False}).status_code == 200
        unset = admin_client.patch(f"/users/{user['id']}", json={"primary_project_id": None})
        assert unset.status_code == 200, unset.text

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        approval_project = project_factory()
        approval = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json={**user_form_approval_data_f(approval_project["id"], []), "status": "APPROVED", "preserve_existing_data": True},
        )
        assert approval.status_code == 200, approval.text
        assert admin_client.get(f"/users/{user['id']}").json()["active"] is True

    def test_approve_with_preserve_keeps_existing_data(
            self,
            nonadmin_client: Client,
            admin_client: Client,
            project_factory,
            user: dict,
    ):
        """Approving without preserve_existing_data should wipe existing projects/submit-nodes and replace with new ones."""

        # Mark the user innactive
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})
        assert r.status_code == 200, ()

        # Give the user an existing project and submit node via a first approval
        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        original_project = project_factory()
        original_submit_node = create_submit_node(admin_client)

        first_approval = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json={**user_form_approval_data_f(original_project["id"], [{"submit_node_id": original_submit_node["id"]}]),
                  "status": "APPROVED", "preserve_existing_data": True},
        )
        assert first_approval.status_code == 200

        # Check that the existing data was not replaced
        user_post_approval_response = admin_client.get(f"/users/{user['id']}")
        assert user_post_approval_response.status_code == 200, ()
        user_post_approval = user_post_approval_response.json()

        assert user_post_approval["active"]
        assert len(user_post_approval["groups"]) == len(user["groups"]), "User should have groups post approval when preserve_existing_data is True"
        assert len(user_post_approval["projects"]) == len(user['projects'])
        assert user_post_approval["projects"][0]["project_id"] == user["projects"][0]["project_id"]
        assert len(user_post_approval["submit_nodes"]) == len(user['submit_nodes'])
        assert user_post_approval["submit_nodes"][0]["name"] == user["submit_nodes"][0]["name"]

        # Check the new projects didn't collide with the old somehow
        assert user_post_approval["projects"][0]["project_id"] != original_project["id"]
        assert user_post_approval["submit_nodes"][0]["name"] != original_submit_node["name"]


class TestApprovalMembership:

    def _approve(self, nonadmin_client, admin_client, user, project, submit_nodes, **fields):
        form_id = nonadmin_client.post("/forms/user-applications", json=user_form_data_f()).json()["id"]
        response = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json={**user_form_approval_data_f(project["id"], submit_nodes), "status": "APPROVED", **fields},
        )
        assert response.status_code == 200, response.text

    def test_approval_removes_old_memberships_and_audits_them(self, nonadmin_client, admin_client, admin_user, project_factory, user):
        old_project_group = user["projects"][0]["project_project_group_id"]
        old_submit_group = user["groups"][0]["group_id"] if user["groups"][0]["group_id"] != old_project_group else user["groups"][1]["group_id"]
        assert admin_client.patch(f"/users/{user['id']}", json={"active": False}).status_code == 200
        project = project_factory()
        new_node = create_submit_node(admin_client)

        self._approve(nonadmin_client, admin_client, user, project, [{"submit_node_id": new_node["id"]}])

        after = admin_client.get(f"/users/{user['id']}").json()
        assert {g["group_id"] for g in after["groups"]} == {project["project_group_id"], new_node["group_id"]}
        assert after["primary_project_id"] == project["id"]
        assert [n["id"] for n in after["submit_nodes"]] == [new_node["id"]]

        removed = {r["group_id"] for r in audit_rows("action = 'member_removed' AND member_user_id = :u", u=user["id"])}
        assert {old_project_group, old_submit_group} <= removed, "Dropped memberships go through remove_member, so they are audited"

        changes = [r["details"]["changes"] for r in audit_rows(
            "action = 'metadata_changed' AND entity = 'users' AND entity_id = :u", u=str(user["id"]))]
        assert [c["primary_project_id"]["new"] for c in changes if "primary_project_id" in c][-1] == project["id"]
        actors = {r["actor_id"] for r in audit_rows("action = 'member_added' AND member_user_id = :u AND group_id = :g", u=user["id"], g=project["project_group_id"])}
        assert actors == {admin_user["id"]}, "The approving staff member is the actor"

    def test_approval_drops_direct_memberships_of_unrelated_groups(self, nonadmin_client, admin_client, project_factory, user, group, group_member):
        parent = admin_client.post("/groups", json={"display_name": f"parent {group['id']}"}).json()
        group_member(parent["id"], member_group_id=group["id"])
        group_member(group["id"], user_id=user["id"])
        assert admin_client.patch(f"/users/{user['id']}", json={"active": False}).status_code == 200

        self._approve(nonadmin_client, admin_client, user, project_factory(), [{"submit_node_id": create_submit_node(admin_client)["id"]}])

        after = admin_client.get(f"/users/{user['id']}").json()
        assert group["id"] not in {g["group_id"] for g in after["groups"]}, "Direct memberships are all replaced"
        assert parent["id"] not in {g["group_id"] for g in after["groups"]}

    def test_preserve_existing_data_changes_no_membership(self, nonadmin_client, admin_client, project_factory, user):
        assert admin_client.patch(f"/users/{user['id']}", json={"active": False}).status_code == 200
        before = admin_client.get(f"/users/{user['id']}").json()

        self._approve(nonadmin_client, admin_client, user, project_factory(), [{"submit_node_id": create_submit_node(admin_client)["id"]}], preserve_existing_data=True)

        after = admin_client.get(f"/users/{user['id']}").json()
        assert after["active"] is True
        assert {g["group_id"] for g in after["groups"]} == {g["group_id"] for g in before["groups"]}
        assert after["primary_project_id"] == before["primary_project_id"]


class TestUserFormTriggers:

    def test_approved_form_cannot_change(self, user: dict, nonadmin_client: Client, admin_client: Client, project_factory):
        """Once a form is approved, a second update should not be allowed."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        approve_response = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json=user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}]),
        )
        assert approve_response.status_code == 200

        second_update_response = admin_client.patch(f"/forms/user-applications/{form_id}", json={"status": "DENIED"})

        assert second_update_response.status_code == 400, (
            f"PATCH /forms/user-applications/{form_id} after approval should return 400, got {second_update_response.status_code}: "
            f"{second_update_response.text}"
        )

    def test_approve_runs_trigger(self, user: dict, nonadmin_client: Client, admin_client: Client, monkeypatch, project_factory):
        """Approving a user form should run the approval side effect."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        task_mock = AsyncMock()
        monkeypatch.setitem(
            forms_routes.form_triggers,
            (FormTypeEnum.USER, FormStatusEnum.PENDING, FormStatusEnum.APPROVED),
            task_mock,
        )

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        update_response = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json=user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}]),
        )

        assert update_response.status_code == 200
        task_mock.assert_called_once()
        [_, call_form_id, call_form], _ = task_mock.call_args
        assert call_form_id == form_id
        assert call_form.status == FormStatusEnum.APPROVED

    def test_approve_activates_user_and_assigns_access(
        self,
        nonadmin_client: Client,
        admin_client: Client,
        project_factory,
        user: dict,
    ):
        """Approve activates the user and adds project and submit-node access."""

        # Mark user innactive for testing
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})

        create_response = nonadmin_client.post("/forms/user-applications", json=user_form_data_f())
        assert create_response.status_code == 201
        form_id = create_response.json()["id"]

        deactivate_response = admin_client.patch(f"/users/{user['id']}", json={"active": False})
        assert deactivate_response.status_code == 200

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        update_response = admin_client.patch(
            f"/forms/user-applications/{form_id}",
            json=user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}]),
        )

        assert update_response.status_code == 200, (
            f"Admin PATCH /forms/user-applications/{form_id} should return 200, got {update_response.status_code}: {update_response.text}"
        )

        user_response = admin_client.get(f"/users/{user['id']}")
        assert user_response.status_code == 200
        updated_user = user_response.json()

        assert updated_user["active"] is True
        assert any(project_membership["project_id"] == project["id"] for project_membership in updated_user["projects"])
        assert any(user_submit["name"] == submit_node["name"] for user_submit in updated_user["submit_nodes"])


@pytest.fixture
def user_without_email(existing_admin_client: Client, project_factory, group_factory, user_factory) -> dict:
    """Fixture that creates a test user and clears their email1 to simulate an OIDC user with no email."""

    project = project_factory()
    user = user_factory(0, project_id=project["id"])

    # Clear email1 to simulate a user with no email from the OIDC provider
    patch_response = existing_admin_client.patch(f"/users/{user['id']}", json={"email1": None})
    assert patch_response.status_code == 200, (
        f"Clearing email1 should return 200, got {patch_response.status_code}: {patch_response.text}"
    )

    user = existing_admin_client.get(f"/users/{user['id']}").json()
    assert user["email1"] is None, "User email1 should be None for this fixture"

    yield user

    existing_admin_client.delete(f"/users/{user['id']}")


class TestEmailOnForm:
    """Tests for the case where a user has no email address from their OIDC provider
    and must supply one via the application form."""

    def test_submit_with_email_succeeds_when_user_has_no_email(
        self,
        user_without_email: dict,
        admin_client: Client,
    ):
        """A user without an email address can submit a form by providing email in the form."""

        # Mark inactive so they can submit
        r = admin_client.patch(f"/users/{user_without_email['id']}", json={"active": False})
        assert r.status_code == 200

        form_data = user_form_data_f()
        form_data["email"] = "noemail_user@example.com"

        client = next(_make_auth_client(user_without_email))
        response = client.post("/forms/user-applications", json=form_data)

        assert response.status_code == 201, (
            f"POST /forms/user-applications with email field should return 201 for user without email1, "
            f"got {response.status_code}: {response.text}"
        )

    def test_submit_without_email_fails_when_user_has_no_email(
        self,
        user_without_email: dict,
        admin_client: Client,
    ):
        """A user without an email address gets an error when they don't provide email in the form."""

        # Mark inactive so they can submit
        r = admin_client.patch(f"/users/{user_without_email['id']}", json={"active": False})
        assert r.status_code == 200

        form_data = user_form_data_f()
        # Explicitly omit email
        form_data.pop("email", None)

        client = next(_make_auth_client(user_without_email))
        response = client.post("/forms/user-applications", json=form_data)

        assert response.status_code != 201, (
            f"POST /forms/user-applications without email should not return 201 when user has no email1, "
            f"got {response.status_code}: {response.text}"
        )

    def test_approve_with_email_sets_user_email(
        self,
        user_without_email: dict,
        admin_client: Client,
        project_factory,
    ):
        """When admin approves a form and the user has no email1, providing email in the patch sets user.email1."""

        # Mark inactive
        r = admin_client.patch(f"/users/{user_without_email['id']}", json={"active": False})
        assert r.status_code == 200

        form_data = user_form_data_f()
        form_data["email"] = "new_email@example.com"

        client = next(_make_auth_client(user_without_email))
        create_response = client.post("/forms/user-applications", json=form_data)

        assert create_response.status_code == 201, (
            f"POST /forms/user-applications should return 201, got {create_response.status_code}: {create_response.text}"
        )
        form_id = create_response.json()["id"]

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        approval_data = user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}])
        approval_data["email"] = "new_email@example.com"

        update_response = admin_client.patch(f"/forms/user-applications/{form_id}", json=approval_data)

        assert update_response.status_code == 200, (
            f"Admin PATCH /forms/user-applications/{form_id} with email should return 200, "
            f"got {update_response.status_code}: {update_response.text}"
        )

        user_response = admin_client.get(f"/users/{user_without_email['id']}")
        assert user_response.status_code == 200
        updated_user = user_response.json()

        assert updated_user["email1"] == "new_email@example.com", (
            f"User email1 should be set to 'new_email@example.com' after approval, got {updated_user['email1']}"
        )
        assert updated_user["active"] is True

    def test_approve_without_email_fails_when_user_has_no_email(
        self,
        user_without_email: dict,
        admin_client: Client,
        project_factory,
    ):
        """When admin approves a form without providing email and user has no email1, it should return 400."""

        # Mark inactive
        r = admin_client.patch(f"/users/{user_without_email['id']}", json={"active": False})
        assert r.status_code == 200

        form_data = user_form_data_f()
        form_data["email"] = "temp@example.com"

        client = next(_make_auth_client(user_without_email))
        create_response = client.post("/forms/user-applications", json=form_data)

        assert create_response.status_code == 201, (
            f"POST /forms/user-applications should return 201, got {create_response.status_code}: {create_response.text}"
        )
        form_id = create_response.json()["id"]

        project = project_factory()
        submit_node = create_submit_node(admin_client)
        # Do NOT include email in the approval patch
        approval_data = user_form_approval_data_f(project["id"], [{"submit_node_id": submit_node["id"]}])

        update_response = admin_client.patch(f"/forms/user-applications/{form_id}", json=approval_data)

        assert update_response.status_code == 400, (
            f"Admin PATCH /forms/user-applications/{form_id} without email for user with no email1 should return 400, "
            f"got {update_response.status_code}: {update_response.text}"
        )

    def test_form_email_field_is_stored(
        self,
        user_without_email: dict,
        admin_client: Client,
    ):
        """The email provided in a form submission should be stored and retrievable."""

        # Mark inactive
        r = admin_client.patch(f"/users/{user_without_email['id']}", json={"active": False})
        assert r.status_code == 200

        submitted_email = "stored_email@example.com"
        form_data = user_form_data_f()
        form_data["email"] = submitted_email

        client = next(_make_auth_client(user_without_email))
        create_response = client.post("/forms/user-applications", json=form_data)

        assert create_response.status_code == 201
        response_json = create_response.json()
        assert response_json.get("email") == submitted_email, (
            f"Submitted email should be stored in the form response, got {response_json.get('email')}"
        )

    def test_user_with_email_can_submit_without_form_email(
        self,
        user: dict,
        nonadmin_client: Client,
        admin_client: Client,
    ):
        """A user who already has email1 from their OIDC provider doesn't need to provide email on the form."""

        # Mark inactive
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})
        assert r.status_code == 200

        form_data = user_form_data_f()
        # Ensure email is not in the form
        form_data.pop("email", None)

        response = nonadmin_client.post("/forms/user-applications", json=form_data)

        assert response.status_code == 201, (
            f"A user with email1 should be able to submit a form without providing email, "
            f"got {response.status_code}: {response.text}"
        )

    def test_department_field_is_stored(
            self,
            user: dict,
            nonadmin_client: Client,
            admin_client: Client,
    ):
        """A user who already has email1 from their OIDC provider doesn't need to provide email on the form."""

        # Mark inactive
        r = admin_client.patch(f"/users/{user['id']}", json={"active": False})
        assert r.status_code == 200

        form_data = user_form_data_f()

        response = nonadmin_client.post("/forms/user-applications", json=form_data)

        assert response.status_code == 201, (
            f"A user with email1 should be able to submit a form without providing email, "
            f"got {response.status_code}: {response.text}"
        )

        data = response.json()
        assert data['content']["department"] is not None
