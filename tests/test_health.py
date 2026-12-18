import pytest
from fastapi.testclient import TestClient

from app.container import Container, set_container
from app.main import app


class FakeDb:
    def __init__(self, error: Exception | None = None):
        self.error = error

    async def query_raw(self, query: str):
        if self.error:
            raise self.error
        return [{"?column?": 1}]


@pytest.fixture
def client():
    # TestClient sans `with` : le lifespan (connexion Prisma) n'est pas lancé, le container est posé à la main
    yield TestClient(app)
    set_container(None)


def test_health(client):
    set_container(Container(db=FakeDb()))
    assert client.get("/health").status_code == 200


def test_health_head(client):
    set_container(Container(db=FakeDb()))
    assert client.head("/health").status_code == 200


def test_health_503_when_database_down(client):
    set_container(Container(db=FakeDb(ConnectionError("down"))))
    assert client.get("/health").status_code == 503
