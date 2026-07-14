def test_register_creates_user_and_tokens(client):
    r = client.post("/auth/register", json={"email": "a@b.com", "password": "password123", "name": "A"})
    assert r.status_code == 201
    body = r.json()
    assert "access_token" in body
    assert "refresh_token" in body
    assert body["token_type"] == "bearer"


def test_duplicate_register_conflicts(client, register):
    register(email="dup@x.com")
    r = client.post("/auth/register", json={"email": "dup@x.com", "password": "password123"})
    assert r.status_code == 409


def test_password_too_short_rejected(client):
    r = client.post("/auth/register", json={"email": "short@x.com", "password": "short"})
    assert r.status_code == 422


def test_login_wrong_password_401(client, register):
    register(email="alice@x.com", password="password123")
    r = client.post("/auth/login", json={"email": "alice@x.com", "password": "wrongpassword"})
    assert r.status_code == 401


def test_login_unknown_email_401(client):
    r = client.post("/auth/login", json={"email": "ghost@x.com", "password": "password123"})
    assert r.status_code == 401


def test_login_success(client, register):
    register(email="bob@x.com", password="password123")
    r = client.post("/auth/login", json={"email": "bob@x.com", "password": "password123"})
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_me_requires_token(client):
    r = client.get("/auth/me")
    assert r.status_code == 401


def test_me_rejects_garbage_token(client, auth_headers):
    r = client.get("/auth/me", headers=auth_headers("not-a-real-jwt"))
    assert r.status_code == 401


def test_me_returns_profile(client, register, auth_headers):
    tokens = register(email="carol@x.com", name="Carol")
    r = client.get("/auth/me", headers=auth_headers(tokens["access_token"]))
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == "carol@x.com"
    assert body["name"] == "Carol"
    assert body["role"] == "owner"


def test_refresh_issues_new_access_token(client, register):
    tokens = register(email="dave@x.com")
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_refresh_with_garbage_token_401(client):
    r = client.post("/auth/refresh", json={"refresh_token": "not-a-real-refresh-token"})
    assert r.status_code == 401


def test_logout_revokes_refresh_token(client, register):
    tokens = register(email="erin@x.com")
    r = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 204

    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_logout_is_idempotent(client, register):
    tokens = register(email="frank@x.com")
    r1 = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    r2 = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert r1.status_code == 204
    assert r2.status_code == 204
