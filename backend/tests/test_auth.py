def test_signup_and_login(client):
    signup = client.post(
        "/api/auth/signup",
        json={"email": "Fan@Example.com", "password": "strong-password-123", "name": "A Fan"},
    )
    assert signup.status_code == 201
    payload = signup.json()
    assert payload["user"]["email"] == "fan@example.com"
    assert payload["user"]["role"] == "fan"
    assert "password_hash" not in payload["user"]
    assert payload["token"]

    login = client.post(
        "/api/auth/login",
        json={"email": "fan@example.com", "password": "strong-password-123"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["id"] == payload["user"]["id"]


def test_duplicate_signup_and_invalid_login_are_rejected(client):
    data = {"email": "fan@example.com", "password": "strong-password-123", "name": "Fan"}
    assert client.post("/api/auth/signup", json=data).status_code == 201
    assert client.post("/api/auth/signup", json=data).status_code == 409
    assert client.post("/api/auth/login", json={"email": data["email"], "password": "wrong"}).status_code == 401


def test_me_requires_valid_token(client):
    assert client.get("/api/auth/me").status_code == 401
    signup = client.post(
        "/api/auth/signup",
        json={"email": "fan@example.com", "password": "strong-password-123", "name": "Fan"},
    )
    token = signup.json()["token"]
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["role"] == "fan"


def test_signup_rejects_blank_name(client):
    response = client.post(
        "/api/auth/signup",
        json={"email": "blank@example.com", "password": "strong-password-123", "name": "   "},
    )
    assert response.status_code == 422
