import asyncio
import os
from typing import Callable

from httpx import Client
from passlib.hash import bcrypt
from sqlalchemy import text
from starlette.testclient import TestClient

from userapp.api.routes import security
from userapp.api.routes.security import hash_api_token
from userapp.api.tests.conftest import BLACK_IP, VALID_CIDR_RANGE, WHITE_IP, _seed_db_url
from userapp.db import connect_engine


def run_sql(statement: str, **params):
    """Run one statement against the test database, returning the first column of the first row, if any."""

    async def _run():
        engine = await connect_engine(_seed_db_url())
        try:
            async with engine.begin() as connection:
                result = await connection.execute(text(statement), params)
                return result.scalar() if result.returns_rows else None
        finally:
            await engine.dispose()

    return asyncio.run(_run())


def stored_hash(token: dict) -> str:
    return run_sql("SELECT token FROM tokens WHERE id = :id", id=token["id"])


def store_bcrypt_hash(token: dict) -> str:
    """Replace a token's stored hash with a bcrypt hash of the same secret"""

    hashed = bcrypt.using(rounds=4).hash(token["token"].split(".", 1)[1])
    run_sql("UPDATE tokens SET token = :hash WHERE id = :id", hash=hashed, id=token["id"])
    return hashed


class TestTokens:

    def test_create_token_non_admin(self, nonadmin_client: Client):
        """Test create token as non-admin"""

        r = nonadmin_client.post("/tokens", json={
                    "description": "Test Token"
        })

        assert r.status_code == 403

    def test_create_token(self, admin_client: Client):
        """Test create token"""

        r = admin_client.post("/tokens", json={
                    "description": "Test Token"
        })

        assert r.status_code == 201
        data = r.json()
        assert "id" in data
        assert data["description"] == "Test Token"
        assert "token" in data
        assert data["created_by"] is not None
        assert "created_at" in data
        assert data["expires_at"] is None

    def test_get_tokens(self, admin_client: Client):
        """Test get tokens"""

        r = admin_client.get("/tokens")

        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)

    def test_use_token_bad_ip_none(self, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate"""

        os.environ.pop('TOKEN_IP_WHITELIST', None)

        with token_client() as client:

            r = client.get(
                "/users"
            )

            assert r.status_code == 200

    def test_use_token_bad_ip_single(self, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate"""

        os.environ['TOKEN_IP_WHITELIST'] = VALID_CIDR_RANGE

        with token_client(BLACK_IP) as client:

            r = client.get(
                "/users"
            )

            assert r.status_code == 403

    def test_use_token_good_ip_single(self, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate"""

        os.environ['TOKEN_IP_WHITELIST'] = VALID_CIDR_RANGE

        with token_client(WHITE_IP) as client:
            r = client.get(
                "/users"
            )

            assert r.status_code == 200

    # Assumes token can GET /users
    def test_use_token_on_unauthed_route(self, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate on an unauthed route"""

        with token_client() as client:
            r = client.get(
                "/groups"
            )

            assert r.status_code == 403

    # Assumes token can GET /users
    def test_use_token_on_unauthed_method(self, token, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate on an unauthed route"""

        with token_client() as client:
            r = client.post(
                f"/tokens/{token['id']}/permissions",
                json={
                    "route": "/tokens",
                    "method": "POST"
                }
            )

            assert r.status_code == 403

    def test_use_token_on_variable_route(self, token, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate on an unauthed route"""

        with token_client() as client:
            r = client.get(
                f"/tokens/{token['id']}"
            )

            assert r.status_code == 200

    def test_use_token_on_nested_router_route(self, token, project, token_client: Callable[[str], TestClient], admin_client: TestClient):
        """Test using token on a route whose prefix comes from a parent router (/managed + /manifest)"""

        r = admin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={"route": "/managed/manifest/projects/{project_id}/users", "method": "PUT"},
        )
        assert r.status_code == 201, r.text

        with token_client() as client:
            r = client.put(f"/managed/manifest/projects/{project['id']}/users", json=[])

            assert r.status_code == 200, r.text

    def test_use_token_on_variable_route_no_permission(self, token, token_client: Callable[[str], TestClient]):
        """Test using token to authenticate on an unauthed route"""

        with token_client() as client:
            r = client.get(
                f"/groups/{token['id'] + 9999}"
            )

            assert r.status_code == 403

    def test_create_token_permission(self, token, admin_client: TestClient):
        """Test creating a token permission"""

        r = admin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={
                "route": "/groups",
                "method": "GET"
            }
        )

        assert r.status_code == 201
        data = r.json()
        assert data["route"] == "/groups"
        assert data["method"] == "GET"

    def test_create_token_permission_invalid_route(self, admin_client: TestClient, token):
        """Test creating a token permission with an invalid route"""

        r = admin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={
                "route": "/invalidroute",
                "method": "GET"
            }
        )

        assert r.status_code == 400

    def test_create_token_permission_invalid_method(self, token, admin_client: TestClient):
        """Test creating a token permission with an invalid method"""

        r = admin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={
                "route": "/users",
                "method": "INVALIDMETHOD"
            }
        )

        assert r.status_code == 400

    def test_add_permission_nonadmin(self, token, nonadmin_client: TestClient):
        """Test creating a token permission as non-admin"""

        r = nonadmin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={
                "route": "/users",
                "method": "GET"
            }
        )

        assert r.status_code == 403

    def test_delete_token_then_use(self, token, token_client: Callable[[str], TestClient], admin_client: TestClient):
        """Test deleting a token then trying to use it"""

        r = admin_client.delete(
            f"/tokens/{token['id']}"
        )
        assert r.status_code == 204

        with token_client() as client:
            r = client.get(
                "/users"
            )

            assert r.status_code == 403

    def test_adding_permission_from_routes_endpoint(self, token, admin_client: TestClient):
        """Test adding a permission to a token from the /routes endpoint"""

        # First get the list of routes to find a valid route and method
        r = admin_client.get("/routes")
        assert r.status_code == 200
        routes = r.json()
        assert isinstance(routes, list)
        assert len(routes) > 0

        # Find a route that is not the tokens route and has a GET method
        route_info = next((route for route in routes if route["route"] != "/tokens" and route['method'] == "GET"), None)
        assert route_info is not None, "No suitable route found for testing"

        r = admin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={
                "route": route_info["route"],
                "method": route_info["method"]
            }
        )

        assert r.status_code == 201

    def test_getting_tokens_permissions(self, token, admin_client: TestClient):
        """Test getting a token's permissions"""

        # First add a permission to ensure there is at least one (fixture already adds GET /users)
        r = admin_client.post(
            f"/tokens/{token['id']}/permissions",
            json={
                "route": "/groups",
                "method": "GET"
            }
        )
        assert r.status_code == 201

        r = admin_client.get(
            f"/tokens/{token['id']}/permissions"
        )

        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)
        assert len(data) > 0

        for p in data:
            assert p['token_id'] == token['id']

    def test_token_stored_as_sha256(self, token, token_client: Callable[[str], TestClient]):
        """Test that a new token is stored as a SHA-256 hash and rejects a wrong secret"""

        assert stored_hash(token) == hash_api_token(token["token"].split(".", 1)[1])

        with token_client() as client:
            r = client.get("/users", headers={"Authorization": f"Bearer {token['id']}.wrong"})
            assert r.status_code == 403

    def test_bcrypt_token_converted_on_use(self, token, token_client: Callable[[str], TestClient]):
        """Test that a token stored as bcrypt works, and is stored as SHA-256 after its first use"""

        store_bcrypt_hash(token)

        with token_client() as client:
            assert client.get("/users").status_code == 200
            assert stored_hash(token) == hash_api_token(token["token"].split(".", 1)[1])
            assert client.get("/users").status_code == 200

    def test_bcrypt_token_not_converted_by_wrong_secret(self, token, token_client: Callable[[str], TestClient]):
        """Test that a wrong secret is rejected and leaves a bcrypt hash in place"""

        hashed = store_bcrypt_hash(token)

        with token_client() as client:
            r = client.get("/users", headers={"Authorization": f"Bearer {token['id']}.wrong"})
            assert r.status_code == 403

        assert stored_hash(token) == hashed

    def test_expired_token_is_not_hashed(self, token, admin_client: TestClient, token_client: Callable[[str], TestClient], monkeypatch):
        """Test that an expired token is rejected without checking its secret"""

        store_bcrypt_hash(token)
        assert admin_client.delete(f"/tokens/{token['id']}").status_code == 204

        def fail(*args):
            raise AssertionError("The secret of an expired token was checked")

        monkeypatch.setattr(security, "verify_api_token", fail)

        with token_client() as client:
            assert client.get("/users").status_code == 403
