# coding: utf-8

from __future__ import annotations

from typing import List

from pydantic import BaseModel

from app.models.sync_device import SyncDevice


class SyncState(BaseModel):
    """SyncState"""

    devices: List[SyncDevice]

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "protected_namespaces": (),
    }
