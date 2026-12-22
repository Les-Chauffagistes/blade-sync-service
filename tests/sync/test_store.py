"""PrismaSyncStore : verrou optimiste et reprises, sur une fausse table qui imite l'API Prisma."""

from types import SimpleNamespace

import pytest
from prisma import Json
from prisma.errors import UniqueViolationError

from app.sync.merge import merge_all, parse_state
from app.sync.store import MAX_ATTEMPTS, ConflictError, PrismaSyncStore


class FakeTable:
    """Imite find_unique / create / update_many de `db.syncaccount`. `before_write` simule un autre appareil."""

    def __init__(self):
        self.rows: dict[str, SimpleNamespace] = {}
        self.before_write = None
        self.writes = 0

    async def find_unique(self, where):
        row = self.rows.get(where["userId"])
        return SimpleNamespace(**vars(row)) if row else None

    async def create(self, data):
        if self.before_write:
            self.before_write()
        if data["userId"] in self.rows:
            raise UniqueViolationError({"user_facing_error": {"error_code": "P2002"}})
        self.writes += 1
        self.rows[data["userId"]] = SimpleNamespace(userId=data["userId"], state=_raw(data["state"]),
                                                    version=data["version"])

    async def update_many(self, where, data):
        if self.before_write:
            self.before_write()
        row = self.rows.get(where["userId"])
        if row is None or row.version != where["version"]:
            return 0
        self.writes += 1
        row.state, row.version = _raw(data["state"]), data["version"]
        return 1


def _raw(value):
    assert isinstance(value, Json)
    return value.data if hasattr(value, "data") else value


def _store():
    table = FakeTable()
    return PrismaSyncStore(SimpleNamespace(syncaccount=table)), table


def _state(mac, name, updated=1):
    return parse_state({"devices": [{"mac": mac, "os": "AxeOS", "name": name, "updatedAt": updated}]})


async def test_get_unknown_account_is_empty():
    store, _ = _store()
    assert await store.get("1") == {"devices": []}


async def test_update_creates_then_merges_and_isolates_accounts():
    store, table = _store()
    await store.update("1", lambda s: merge_all([s, _state("AA:01", "a")]))
    await store.update("1", lambda s: merge_all([s, _state("AA:02", "b")]))
    await store.update("2", lambda s: merge_all([s, _state("BB:01", "c")]))
    assert [d["mac"] for d in (await store.get("1"))["devices"]] == ["AA:01", "AA:02"]
    assert [d["mac"] for d in (await store.get("2"))["devices"]] == ["BB:01"]
    assert table.rows["1"].version == 2


async def test_idempotent_update_writes_nothing():
    store, table = _store()
    fn = lambda s: merge_all([s, _state("AA:01", "a")])  # noqa: E731
    await store.update("1", fn)
    writes = table.writes
    await store.update("1", fn)
    assert table.writes == writes and table.rows["1"].version == 1


async def test_retry_when_another_device_writes_in_between():
    store, table = _store()
    await store.update("1", lambda s: merge_all([s, _state("AA:01", "a")]))
    interfered = []

    def other_device():
        if not interfered:
            interfered.append(True)
            row = table.rows["1"]
            row.state = merge_all([parse_state(row.state), _state("AA:09", "autre")])
            row.version += 1

    table.before_write = other_device
    result = await store.update("1", lambda s: merge_all([s, _state("AA:02", "b")]))
    assert [d["mac"] for d in result["devices"]] == ["AA:01", "AA:02", "AA:09"]  # rien de perdu
    assert [d["mac"] for d in (await store.get("1"))["devices"]] == ["AA:01", "AA:02", "AA:09"]


async def test_retry_on_concurrent_creation():
    store, table = _store()
    interfered = []

    def other_device():
        if not interfered:
            interfered.append(True)
            table.rows["1"] = SimpleNamespace(userId="1", state=_state("AA:09", "autre"), version=1)

    table.before_write = other_device
    result = await store.update("1", lambda s: merge_all([s, _state("AA:02", "b")]))
    assert [d["mac"] for d in result["devices"]] == ["AA:02", "AA:09"]


async def test_gives_up_after_repeated_conflicts():
    store, table = _store()
    await store.update("1", lambda s: merge_all([s, _state("AA:01", "a")]))
    calls = []

    def always_other():
        calls.append(1)
        table.rows["1"].version += 1

    table.before_write = always_other
    with pytest.raises(ConflictError):
        await store.update("1", lambda s: merge_all([s, _state("AA:02", "b")]))
    assert len(calls) == MAX_ATTEMPTS


async def test_rejected_update_writes_nothing():
    store, table = _store()

    def boom(_):
        raise ValueError("rejeté")

    with pytest.raises(ValueError):
        await store.update("1", boom)
    assert table.rows == {}
