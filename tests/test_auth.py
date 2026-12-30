def test_login_returns_tokens_and_profile(client, seed_user) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "student-01", "password": "correct horse battery"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["refresh_token"]
    assert body["user"]["username"] == "student-01"
    assert body["user"]["must_change_password"] is True


def test_login_rejects_invalid_password(client, seed_user) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "student-01", "password": "wrong password"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_me_requires_valid_bearer_token(client, seed_user) -> None:
    unauthorized = client.get("/api/v1/auth/me")
    assert unauthorized.status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "student-01", "password": "correct horse battery"},
    )
    access_token = login.json()["access_token"]
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    assert response.status_code == 200
    assert response.json()["username"] == "student-01"


def test_refresh_rotates_token_and_logout_revokes_it(client, seed_user) -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "student-01", "password": "correct horse battery"},
    )
    old_refresh = login.json()["refresh_token"]

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["refresh_token"]
    assert new_refresh != old_refresh

    replay = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert replay.status_code == 401

    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_refresh},
    )
    assert logout.status_code == 204


def test_change_password_requires_current_password(client, seed_user) -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "student-01", "password": "correct horse battery"},
    )
    access_token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    denied = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={
            "current_password": "wrong password",
            "new_password": "a-new-secure-password",
        },
    )
    assert denied.status_code == 400

    changed = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={
            "current_password": "correct horse battery",
            "new_password": "a-new-secure-password",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False
