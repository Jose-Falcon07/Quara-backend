"""Fixtures compartidos de pytest con BD SQLite aislada y cliente FastAPI autenticado."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db, reconfigure_database
from app.main import app
from app.services import seed_service
from app.services.queue_service import queue_service
from app.services.stack_service import stack_service


@pytest.fixture()
def api_ctx(tmp_path: Path) -> Tuple[TestClient, Dict[str, str], Path]:
    """Crea una BD SQLite nueva con el escenario de 6 meses y devuelve cliente + headers JWT."""
    db_file = tmp_path / "quara_test.db"
    reconfigure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()
    with SessionLocal() as db:
        seed_service.reset_demo_scenario(db)

    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={
                "username": seed_service.DEMO_USERNAME,
                "password": seed_service.DEMO_PASSWORD,
            },
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        yield client, headers, db_file

    stack_service.clear_memory()
    queue_service.clear_memory()
