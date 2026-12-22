# coding: utf-8

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, StrictInt, StrictStr

from app.models.sync_preset import SyncPreset


class SyncDevice(BaseModel):
    """SyncDevice"""

    mac: StrictStr
    os: StrictStr
    name: StrictStr
    updated_at: StrictInt = Field(alias="updatedAt")
    deleted_at: Optional[StrictInt] = Field(default=None, alias="deletedAt")
    ip: Optional[StrictStr] = None
    base_url: Optional[StrictStr] = Field(default=None, alias="baseUrl")
    address_updated_at: Optional[StrictInt] = Field(default=0, alias="addressUpdatedAt")
    presets: Optional[List[SyncPreset]] = None

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "protected_namespaces": (),
    }
