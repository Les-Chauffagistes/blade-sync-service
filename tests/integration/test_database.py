"""Intégration : vrai Postgres (testcontainers), migrations Prisma appliquées, lifespan réel. Nécessite Docker."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def database_url():
    with PostgresContainer("postgres:16-alpine", driver=None) as postgres:
        url = postgres.get_connection_url()
        subprocess.run(
            [str(Path(sys.executable).parent / "prisma"), "migrate", "deploy"],
            check=True,
            cwd=ROOT,
            env={**os.environ, "DATABASE_URL": url},
        )
        yield url


def test_lifespan_connects_prisma_and_health_is_ok(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def _token(secret: str, sub: str = "7") -> str:
    import base64
    import hashlib
    import hmac
    import json
    import time

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps({"sub": sub, "type": "access", "exp": time.time() + 600}).encode())
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{b64(sig)}"


def test_devices_round_trip_on_real_database(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    from app.main import app
    from settings import settings

    headers = {"Authorization": _token(settings.jwt_secret)}
    device = {"mac": "aa:01", "os": "AxeOS", "name": "Salon", "updatedAt": 10,
              "presets": [{"id": "p1", "name": "Eco", "updatedAt": 1}]}
    with TestClient(app) as client:
        assert client.get("/v1/devices", headers=headers).json() == {"devices": []}
        first = client.post("/v1/devices", headers=headers, json={"devices": [device]})
        assert first.status_code == 200
        again = client.post("/v1/devices", headers=headers, json={"devices": [device]})
        assert again.json() == first.json() == client.get("/v1/devices", headers=headers).json()
        renamed = client.post("/v1/devices", headers=headers, json={"devices": [{**device, "name": "Cuisine", "updatedAt": 20}]})
        assert renamed.json()["devices"][0]["name"] == "Cuisine"
        assert client.get("/v1/devices", headers={"Authorization": _token(settings.jwt_secret, "8")}).json() == {"devices": []}
