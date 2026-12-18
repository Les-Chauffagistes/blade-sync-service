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
