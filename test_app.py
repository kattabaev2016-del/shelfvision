import os
import tempfile
from pathlib import Path


def test_health(monkeypatch):
    with tempfile.TemporaryDirectory() as temp_dir:
        monkeypatch.setenv("SECRET_KEY", "test-secret")
        monkeypatch.setenv("RESET_PASSWORD", "201100")

        import app as shelfvision

        test_db = Path(temp_dir) / "test.db"
        monkeypatch.setattr(shelfvision, "DB_PATH", test_db)
        shelfvision.init_db()

        client = shelfvision.app.test_client()
        response = client.get("/health")
        assert response.status_code == 200
        assert response.get_json() == {"status": "ok"}


def test_bootstrap_contains_84_branches(monkeypatch):
    with tempfile.TemporaryDirectory() as temp_dir:
        import app as shelfvision

        test_db = Path(temp_dir) / "test.db"
        monkeypatch.setattr(shelfvision, "DB_PATH", test_db)
        shelfvision.init_db()

        client = shelfvision.app.test_client()
        response = client.get("/api/bootstrap")
        assert response.status_code == 200
        payload = response.get_json()
        assert len(payload["branches"]) == 84
        assert len(payload["merchandisers"]) == 12
