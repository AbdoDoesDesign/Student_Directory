import importlib
import sys

import pytest


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("APP_TITLE", "Test Directory")
    sys.modules.pop("app", None)
    app_module = importlib.import_module("app")
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def test_index_shows_title_from_env(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Test Directory" in resp.data
    assert b"No students yet." in resp.data


def test_add_student_is_listed(client):
    resp = client.post("/add", data={"name": "Ada Lovelace", "email": "ada@example.com"},
                       follow_redirects=True)
    assert resp.status_code == 200
    assert b"Ada Lovelace" in resp.data
    assert b"ada@example.com" in resp.data


def test_invalid_email_rejected(client):
    resp = client.post("/add", data={"name": "Bob", "email": "not-an-email"})
    assert resp.status_code == 400


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}
