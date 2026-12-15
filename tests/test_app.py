from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("langgraph")

from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    import covenantdesk.app.main as main

    monkeypatch.setattr(main, "STATE", tmp_path)
    return TestClient(main.app)


def test_watchlist_page(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "Navi Finserv" in r.text and "Muthoot" in r.text


def test_issuer_page_and_api(client: TestClient) -> None:
    assert "Sign-off" in client.get("/issuer/navi").text
    assert client.get("/api/issuer/muthoot").json()["issuer"] == "Muthoot Finance"
    assert (
        "INE583D07687" in client.get("/issuer/ugro").text
        or client.get("/issuer/ugro").status_code == 200
    )
    assert client.get("/issuer/nobody").status_code == 404


def test_signoff_refuses_then_accepts(client: TestClient) -> None:
    r = client.post("/issuer/navi/signoff", data={"decision": "approve", "reviewer": "K"})
    assert "Decision refused" in r.text
    r = client.post(
        "/issuer/navi/signoff",
        data={"decision": "escalate", "reviewer": "K", "note": "TNW untestable"},
    )
    assert "escalated" in r.text
    pdf = next(line for line in r.text.split("'") if line.endswith(".pdf"))
    assert client.get(pdf).status_code == 200
    assert "Chain intact" in client.get("/audit/navi").text


def test_no_path_traversal(client: TestClient) -> None:
    assert client.get("/results/..%2Fpyproject.toml").status_code == 404
    assert client.get("/reports/..%2F..%2Fpyproject.toml").status_code == 404
