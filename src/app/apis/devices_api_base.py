# coding: utf-8

from typing import ClassVar, Dict, List, Tuple  # noqa: F401

from app.models.error import Error
from app.models.sync_state import SyncState
from app.models.extra_models import TokenModel  # noqa: F401


class BaseDevicesApi:
    subclasses: ClassVar[Tuple] = ()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        BaseDevicesApi.subclasses = BaseDevicesApi.subclasses + (cls,)
    async def get_devices(
        self,
    ) -> SyncState:
        ...


    async def post_devices(
        self,
        sync_state: SyncState,
    ) -> SyncState:
        ...
