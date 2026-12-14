import uuid
import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def auth_headers(client: TestClient) -> dict[str, str]:
    unique = uuid.uuid4().hex[:8]
    email = f"test-{unique}@example.com"
    password = "testpassword123"

    # Adjust these paths/fields if your auth routes use different names
    reg_res = client.post(
        "/auth/register",
        json={
            "org_name": f"Test Org {unique}",
            "email": email,
            "password": password,
        },
    )
    assert reg_res.status_code in (200, 201), reg_res.text

    login_res = client.post(
        "/auth/login",
        data={"username": email, "password": password},
    )
    assert login_res.status_code == 200, login_res.text
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_check(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200


def test_unauthenticated_runs_rejected(client: TestClient):
    res = client.get("/runs")
    assert res.status_code == 401


def test_create_run_rejects_cycle(client: TestClient, auth_headers: dict[str, str]):
    payload = {
        "name": "Cyclic Run",
        "tasks": [
            {"key": "a", "job_type": "sleep", "depends_on": ["b"]},
            {"key": "b", "job_type": "sleep", "depends_on": ["a"]},
        ],
    }
    res = client.post("/runs", json=payload, headers=auth_headers)
    assert res.status_code == 400


def test_create_and_cancel_run(client: TestClient, auth_headers: dict[str, str]):
    payload = {
        "name": "Cancelable Run",
        "tasks": [
            {"key": "step_1", "job_type": "sleep", "depends_on": []},
            {"key": "step_2", "job_type": "sleep", "depends_on": ["step_1"]},
        ],
    }
    create_res = client.post("/runs", json=payload, headers=auth_headers)
    assert create_res.status_code == 201, create_res.text
    run_id = create_res.json()["run_id"]

    # First cancel should succeed
    cancel_res = client.post(f"/runs/{run_id}/cancel", headers=auth_headers)
    assert cancel_res.status_code == 200, cancel_res.text
    assert cancel_res.json()["status"] == "cancelled"

    # Second cancel on an already cancelled run should return 409
    second_cancel = client.post(f"/runs/{run_id}/cancel", headers=auth_headers)
    assert second_cancel.status_code == 409