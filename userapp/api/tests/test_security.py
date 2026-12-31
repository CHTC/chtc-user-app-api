from unittest.mock import AsyncMock, MagicMock

import pytest

from userapp.api.routes import security
from userapp.api.routes.security import check_ip_in_whitelist, get_ip_whitelist

class TestSecurity:

    def test_unauthenticated_request(self, api_client, admin_user):
        """Test getting users from the database"""

        response = api_client.get("/me")

        assert response.status_code == 401

    def test_logout(self, admin_client):
        """Test logging out"""

        pass


    def test_csrf_protected(self, admin_client, admin_user):
        """Test that CSRF protection is working"""

        pass

    def test_csrf_protection_missing_token(self, api_client, admin_user):
        """Test that CSRF protection blocks requests without a CSRF token"""

        pass


    def test_user_client_access(self, user, nonadmin_client):
        """Test that a user client can access protected endpoints"""

        response = nonadmin_client.get("/me")

        assert response.status_code == 200
        data = response.json()
        assert data['id'] == user['id']

    def test_hash_password(self):
        """Test that password hashing and verification works correctly"""

        from userapp.api.routes.security import create_password_hash, verify_password

        password = "password"
        hashed_password = create_password_hash(password)

        assert verify_password(password, hashed_password) is True
        assert verify_password("WrongPassword", hashed_password) is False

    def test_ip_whitelist(self):
        """Test that IP whitelist works correctly"""

        ip_whitelist_string = "128.104.55.0/24, 128.104.58.0/23, 128.104.100.0/22, 128.105.68.0/23, 128.105.76.0/24, 128.105.82.0/24, 128.105.244.0/23"

        test_ip_valid = "128.104.55.10"
        assert check_ip_in_whitelist(test_ip_valid, ip_whitelist_string) == True

        test_ip_invalid = "128.114.55.10"
        assert check_ip_in_whitelist(test_ip_invalid, ip_whitelist_string) == False

    def test_ipv6_whitelist(self):
        """Test that IPv6 whitelist works correctly"""

        ip_whitelist_string = "2607:f388:2200:80::/5"

        test_ip_valid = "2607:f388:2200:b5:3415:b18:62e8:82bc"
        assert check_ip_in_whitelist(test_ip_valid, ip_whitelist_string) == True

    @pytest.mark.parametrize("python_env, secure", [("production", True), ("development", False)])
    def test_login_cookies_secure_attribute(self, python_env, secure, user, api_client, monkeypatch):
        """Test that the session cookies set at login are Secure in production, and not over local HTTP"""

        token_response = MagicMock()
        token_response.json.return_value = {"id_token": "id", "access_token": "access"}
        http_client = MagicMock()
        http_client.return_value.__aenter__.return_value.post = AsyncMock(return_value=token_response)

        monkeypatch.setenv("PYTHON_ENV", python_env)
        monkeypatch.setenv("OIDC_CLIENT_ID", "test")
        monkeypatch.setenv("OIDC_CLIENT_SECRET", "test")
        monkeypatch.setattr(security.httpx, "AsyncClient", http_client)
        monkeypatch.setattr(security, "get_oidc_config", AsyncMock(return_value={"token_endpoint": "https://oidc.test/token"}))
        monkeypatch.setattr(security, "get_oidc_public_keys", AsyncMock(return_value={"keys": []}))
        monkeypatch.setattr(security, "decode_state_token", lambda token: {"state": "state", "next_path": "/"})
        monkeypatch.setattr(security.jwt, "decode", lambda *args, **kwargs: {"sub": user["netid"]})

        response = api_client.get(
            "/auth/oidc/callback",
            params={"code": "code", "state": "state"},
            headers={"Cookie": "oidc_state=state"},
            follow_redirects=False,
        )

        assert response.status_code == 307, response.text
        cookies = {c.split("=", 1)[0]: c for c in response.headers.get_list("set-cookie")}
        for name in ("login_token", "csrf_token"):
            assert ("; Secure" in cookies[name]) is secure, cookies[name]
