import pytest
from fastapi.testclient import TestClient

from roboscenario import laundry_pbr_web
from roboscenario.web import create_app


@pytest.mark.parametrize("qualified", [False, True])
def test_readiness_uses_startup_capability_without_repeated_asset_scans(tmp_path, monkeypatch, qualified):
    checks = []
    monkeypatch.setattr(laundry_pbr_web, "current_rover_available", lambda: checks.append(True) or qualified)
    app = create_app(tmp_path)
    assert len(checks) == 1
    with TestClient(app) as client:
        for _ in range(3):
            response = client.get("/api/app")
            assert response.status_code == 200
            assert response.json()["laundry_rover"] is qualified
    assert len(checks) == 1
