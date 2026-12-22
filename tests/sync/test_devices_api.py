import base64
import hashlib
import hmac
import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.apis.devices_api import router
from app.container import Container, set_container
from app.errors import BodyLimitMiddleware, install_error_handlers
from app.sync.merge import MAX_DEVICES, parse_state
from settings import settings


class MemoryStore:
    def __init__(self):
        self.accounts: dict[str, dict] = {}

    async def get(self, user_id):
        return self.accounts.get(user_id, {"devices": []})

    async def update(self, user_id, fn):
        new = fn(await self.get(user_id))
        self.accounts[user_id] = new
        return new


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(sub="42", *, secret=None, typ="access", exp=None, alg="HS256"):
    header = _b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"sub": sub, "type": typ, "exp": exp if exp is not None else time.time() + 600}).encode())
    sig = hmac.new((secret or settings.jwt_secret).encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(sig)}"


@pytest.fixture
def store():
    store = MemoryStore()
    set_container(Container(db=None, sync_store=store))
    yield store
    set_container(None)


@pytest.fixture
def client(store):
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware)
    install_error_handlers(app)
    app.include_router(router)
    return TestClient(app)


def auth(sub="42", **kw):
    return {"Authorization": token(sub, **kw)}


def device(mac="AA:01", name="Salon", updated=10, **extra):
    return {"mac": mac, "os": "AxeOS", "name": name, "updatedAt": updated, **extra}


# --- authentification ---


def test_401_without_header(client):
    assert client.get("/v1/devices").status_code == 401
    assert client.post("/v1/devices", json={"devices": []}).status_code == 401


@pytest.mark.parametrize("headers", [
    {"Authorization": "n'importe quoi"},
    {"Authorization": token(secret="autre-secret")},
    {"Authorization": token(typ="relay")},
    {"Authorization": token(exp=time.time() - 10)},
    {"Authorization": token(alg="none")},
    {"Authorization": token(sub="")},
], ids=["format", "signature", "type", "expiré", "alg", "sub vide"])
def test_401_invalid_token(client, headers):
    assert client.get("/v1/devices", headers=headers).status_code == 401
    assert client.post("/v1/devices", json={"devices": []}, headers=headers).status_code == 401


def test_raw_and_bearer_tokens_accepted(client):
    assert client.get("/v1/devices", headers=auth()).status_code == 200
    assert client.get("/v1/devices", headers={"Authorization": "Bearer " + token()}).status_code == 200


# --- GET / POST ---


def test_get_empty(client):
    r = client.get("/v1/devices", headers=auth())
    assert r.status_code == 200 and r.json() == {"devices": []}


def test_post_merges_and_returns_full_state_without_nulls(client):
    r = client.post("/v1/devices", headers=auth(), json={"devices": [
        device("aa:01", presets=[{"id": "p1", "name": "Eco", "updatedAt": 1, "frequency": 490}])]})
    assert r.status_code == 200
    assert r.json() == {"devices": [{
        "mac": "AA:01", "os": "AxeOS", "name": "Salon", "updatedAt": 10, "addressUpdatedAt": 0,
        "presets": [{"id": "p1", "name": "Eco", "updatedAt": 1, "frequency": 490, "fanMode": "AUTO"}]}]}
    assert client.get("/v1/devices", headers=auth()).json() == r.json()


def test_partial_body_never_deletes_and_post_is_idempotent(client):
    client.post("/v1/devices", headers=auth(), json={"devices": [device("AA:01"), device("AA:02")]})
    r1 = client.post("/v1/devices", headers=auth(), json={"devices": [device("AA:01", name="Renommé", updated=20)]})
    assert [d["mac"] for d in r1.json()["devices"]] == ["AA:01", "AA:02"]
    assert r1.json()["devices"][0]["name"] == "Renommé"
    r2 = client.post("/v1/devices", headers=auth(), json={"devices": [device("AA:01", name="Renommé", updated=20)]})
    assert r2.json() == r1.json()
    assert client.post("/v1/devices", headers=auth(), json={"devices": []}).json() == r1.json()


def test_tombstone_kept_and_not_resurrected(client):
    client.post("/v1/devices", headers=auth(), json={"devices": [device(updated=10)]})
    client.post("/v1/devices", headers=auth(), json={"devices": [device(updated=30, deletedAt=30)]})
    r = client.post("/v1/devices", headers=auth(), json={"devices": [device(updated=10)]})  # appareil en retard
    assert r.json()["devices"][0]["deletedAt"] == 30


def test_accounts_are_isolated(client):
    client.post("/v1/devices", headers=auth("1"), json={"devices": [device("AA:01")]})
    assert client.get("/v1/devices", headers=auth("2")).json() == {"devices": []}


def test_unknown_os_and_unknown_fields(client):
    r = client.post("/v1/devices", headers=auth(), json={"devices": [{**device(), "os": "FutureMiner", "x": 1}], "y": 2})
    d = r.json()["devices"][0]
    assert d["os"] == "FutureMiner" and "x" not in d


def test_future_timestamps_are_clamped(client):
    far = int(time.time() * 1000) + 10**12
    r = client.post("/v1/devices", headers=auth(), json={"devices": [device(updated=far, addressUpdatedAt=far)]})
    now = int(time.time() * 1000)
    d = r.json()["devices"][0]
    assert d["updatedAt"] <= now + 1000 and d["addressUpdatedAt"] <= now + 1000
    # un renommage honnête postérieur à l'horloge corrigée l'emporte
    r2 = client.post("/v1/devices", headers=auth(), json={"devices": [device(name="Autre", updated=now + 5000)]})
    assert r2.json()["devices"][0]["name"] == "Autre"


# --- erreurs ---


@pytest.mark.parametrize("body", [
    {"devices": [{**device(), "baseUrl": "http://x.example.org"}]},
    {"devices": [device(mac="")]},
    {"devices": [{**device(), "updatedAt": 1.5}]},
    {"devices": [{**device(), "updatedAt": "1"}]},
    {"devices": [{**device(), "presets": [{"id": "p", "name": "x", "updatedAt": 1, "fanMode": "TURBO"}]}]},
    {"devices": [{"mac": "A", "os": "o", "name": "n"}]},
    {"devices": "x"},
    {},
    [],
], ids=["http", "mac vide", "float", "chaîne", "fanMode", "champ manquant", "devices", "vide", "liste"])
def test_400_and_nothing_stored(client, store, body):
    r = client.post("/v1/devices", headers=auth(), json=body)
    assert r.status_code == 400 and "error" in r.json()
    assert store.accounts == {}


def test_400_on_invalid_json_and_missing_body(client, store):
    assert client.post("/v1/devices", headers={**auth(), "Content-Type": "application/json"}, content=b"{").status_code == 400
    assert client.post("/v1/devices", headers=auth()).status_code == 400
    assert store.accounts == {}


def test_400_when_limit_exceeded_and_state_unchanged(client, store):
    full = {"devices": [device(f"AA:{n:03d}") for n in range(MAX_DEVICES)]}
    assert client.post("/v1/devices", headers=auth(), json=full).status_code == 200
    before = dict(store.accounts)
    r = client.post("/v1/devices", headers=auth(), json={"devices": [device("ZZ:01")]})
    assert r.status_code == 400
    assert store.accounts == before
    # supprimer un mineur reste possible à la limite
    assert client.post("/v1/devices", headers=auth(), json={"devices": [device("AA:000", updated=20, deletedAt=20)]}).status_code == 200


def test_413_when_body_too_large(client, store):
    big = {"devices": [device(name="x" * 255)] , "padding": "y" * (1024 * 1024)}
    r = client.post("/v1/devices", headers=auth(), json=big)
    assert r.status_code == 413
    assert store.accounts == {}


def test_413_without_content_length(client, store):
    def chunks():
        yield b'{"devices": [], "padding": "'
        yield b"y" * (1024 * 1024 + 10)
        yield b'"}'

    r = client.post("/v1/devices", headers={**auth(), "Content-Type": "application/json"}, content=chunks())
    assert r.status_code == 413


def test_body_just_under_limit_is_accepted(client):
    body = json.dumps({"devices": [], "padding": "y" * (1024 * 1024 - 100)}).encode()
    assert len(body) < 1024 * 1024
    r = client.post("/v1/devices", headers={**auth(), "Content-Type": "application/json"}, content=body)
    assert r.status_code == 200


def test_state_stored_is_parseable(client, store):
    client.post("/v1/devices", headers=auth(), json={"devices": [device()]})
    assert parse_state(store.accounts["42"]) == store.accounts["42"]
