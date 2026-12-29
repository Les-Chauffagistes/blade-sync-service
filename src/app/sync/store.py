import logging
from collections.abc import Callable
from typing import Protocol

from prisma import Json
from prisma.errors import UniqueViolationError

from app.sync.merge import parse_state

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 10
EMPTY: dict = {"devices": []}


class SyncStore(Protocol):
    async def get(self, user_id: str) -> dict: ...

    async def update(self, user_id: str, fn: Callable[[dict], dict]) -> dict:
        """Applique `fn(état normalisé) -> nouvel état` de façon atomique et renvoie l'état enregistré."""
        ...

    async def delete(self, user_id: str) -> None:
        """Efface tout ce qui appartient au compte. Sans effet s'il n'a rien."""
        ...


class ConflictError(Exception):
    """Écritures concurrentes : `MAX_ATTEMPTS` reprises n'ont pas suffi."""


class PrismaSyncStore:
    def __init__(self, db):
        self._table = db.syncaccount

    async def get(self, user_id: str) -> dict:
        row = await self._table.find_unique(where={"userId": user_id})
        return parse_state(row.state) if row else EMPTY

    async def delete(self, user_id: str) -> None:
        await self._table.delete_many(where={"userId": user_id})

    async def update(self, user_id: str, fn: Callable[[dict], dict]) -> dict:
        for _ in range(MAX_ATTEMPTS):
            row = await self._table.find_unique(where={"userId": user_id})
            current = parse_state(row.state) if row else EMPTY
            new = fn(current)
            if row is None:
                try:
                    await self._table.create(data={"userId": user_id, "state": Json(new), "version": 1})
                except UniqueViolationError:
                    continue  # un autre appareil vient de créer la ligne : on refusionne dessus
                return new
            if new == current:
                return new  # idempotent : rien à écrire
            changed = await self._table.update_many(
                where={"userId": user_id, "version": row.version},
                data={"state": Json(new), "version": row.version + 1},
            )
            if changed:
                return new
        logger.warning("Conflits d'écriture répétés pour un compte de synchronisation")
        raise ConflictError()
