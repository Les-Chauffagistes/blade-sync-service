import logging
import time

from fastapi.responses import JSONResponse

from app.apis.devices_api_base import BaseDevicesApi
from app.auth import current_user_id
from app.container import get_container
from app.models.sync_state import SyncState
from app.sync.merge import SyncValidationError, check_limits, clamp_future, merge_all, parse_state, purge_tombstones, to_wire
from settings import settings

logger = logging.getLogger(__name__)

DAY_MS = 24 * 3600 * 1000


def _now_ms() -> int:
    return int(time.time() * 1000)


class DevicesApi(BaseDevicesApi):
    async def get_devices(self) -> SyncState:
        state = await get_container().get_sync_store.get(current_user_id.get())
        return JSONResponse(to_wire(state))

    async def post_devices(self, sync_state: SyncState) -> SyncState:
        if sync_state is None:
            raise SyncValidationError("corps manquant")
        incoming = parse_state(sync_state.model_dump(by_alias=True, exclude_none=True))

        def fuse(stored: dict) -> dict:
            now = _now_ms()
            merged = merge_all([stored, clamp_future(incoming, now)])
            if settings.tombstone_retention_days is not None:
                merged = purge_tombstones(merged, now - settings.tombstone_retention_days * DAY_MS)
            check_limits(merged)
            return merged

        merged = await get_container().get_sync_store.update(current_user_id.get(), fuse)
        return JSONResponse(to_wire(merged))
