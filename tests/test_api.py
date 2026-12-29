import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from applytrack.api import create_app

JOB = {"company": "Acme", "role": "AI Intern"}


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test.db")


@pytest.fixture
def app(db_path):
    return create_app(db_path)


def user(app, email):
    client = TestClient(app)
    response = client.post("/api/register", json={"email": email, "password": "password123"})
    assert response.status_code == 201
    return client


@pytest.fixture
def client(app):
    return user(app, "a@example.com")


def add(client, **fields):
    response = client.post("/api/applications", json=JOB | fields)
    assert response.status_code == 201
    return response.json()


def test_login_is_required(app):
    for path in ("applications", "stats", "export.csv"):
        assert TestClient(app).get(f"/api/{path}").status_code == 401


def test_login_logout(app, client):
    other = TestClient(app)
    login = {"email": "A@Example.com", "password": "password123"}
    assert other.post("/api/login", json=login | {"password": "wrong-password"}).status_code == 401
    assert other.post("/api/login", json=login).status_code == 200
    assert other.get("/api/applications").status_code == 200
    token = other.cookies["session"]
    other.post("/api/logout")
    # The old token must stop working on the server, not only disappear from the browser.
    replay = TestClient(app, cookies={"session": token})
    assert replay.get("/api/applications").status_code == 401


def test_duplicate_email(app, client):
    body = {"email": "a@example.com", "password": "password123"}
    assert TestClient(app).post("/api/register", json=body).status_code == 409


def test_expired_session(client, db_path):
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE sessions SET expires_at = 1")
    assert client.get("/api/applications").status_code == 401


def test_secrets_are_not_stored_in_plain_text(client, db_path):
    with sqlite3.connect(db_path) as db:
        dump = "\n".join(db.iterdump())
    assert "password123" not in dump
    assert client.cookies["session"] not in dump


def test_users_cannot_touch_each_others_data(app, client):
    job = add(client)
    other = user(app, "b@example.com")
    url = f"/api/applications/{job['id']}"
    assert other.get("/api/applications").json() == []
    assert other.put(url, json=JOB).status_code == 404
    assert other.delete(url).status_code == 404
    assert other.get(url + "/history").status_code == 404
    assert len(client.get("/api/applications").json()) == 1


def test_update_records_status_history(client):
    job = add(client)
    url = f"/api/applications/{job['id']}"
    client.put(url, json=JOB | {"status": "applied"})
    client.put(url, json=JOB | {"status": "applied", "notes": "emailed"})
    history = client.get(url + "/history").json()
    assert [change["status"] for change in history] == ["saved", "applied"]


def test_sorted_by_deadline_filtered_and_searched(client):
    add(client, company="NoDate")
    add(client, company="Late", deadline="2030-02-01", status="applied")
    add(client, company="Early", deadline="2030-01-01")

    def names(**params):
        return [a["company"] for a in client.get("/api/applications", params=params).json()]

    assert names() == ["Early", "Late", "NoDate"]
    assert names(status="applied") == ["Late"]
    assert names(q="ear") == ["Early"]
    assert names(q="%") == []


def test_stats(client):
    soon = (date.today() + timedelta(days=3)).isoformat()
    add(client, deadline=soon)
    add(client, deadline=soon, status="applied")
    stats = client.get("/api/stats").json()
    assert stats["by_status"]["applied"] == 1
    assert stats["due_this_week"] == 1


def test_delete(client):
    job = add(client)
    assert client.delete(f"/api/applications/{job['id']}").status_code == 204
    assert client.get("/api/applications").json() == []


@pytest.mark.parametrize(
    "bad", [{"company": ""}, {"status": "ghosted"}, {"link": "javascript:alert(1)"}, {"deadline": "soon"}]
)
def test_invalid_input(client, bad):
    assert client.post("/api/applications", json=JOB | bad).status_code == 422


def test_export_neutralises_formulas(client):
    add(client, company="=1+1")
    assert "'=1+1" in client.get("/api/export.csv").text
