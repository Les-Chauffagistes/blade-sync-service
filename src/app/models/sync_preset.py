# coding: utf-8

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, StrictInt, StrictStr, field_validator


class SyncPreset(BaseModel):
    """SyncPreset"""

    id: StrictStr
    name: StrictStr
    frequency: Optional[StrictInt] = None
    voltage: Optional[StrictInt] = None
    fan_speed: Optional[StrictInt] = Field(default=None, alias="fanSpeed")
    target_temp: Optional[StrictInt] = Field(default=None, alias="targetTemp")
    fan_mode: Optional[StrictStr] = Field(default="AUTO", alias="fanMode")
    updated_at: StrictInt = Field(alias="updatedAt")
    deleted_at: Optional[StrictInt] = Field(default=None, alias="deletedAt")

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "protected_namespaces": (),
    }

    @field_validator("fan_mode")
    @classmethod
    def fan_mode_validate_enum(cls, value):
        if value is not None and value not in ("AUTO", "MANUAL"):
            raise ValueError("must be one of enum values ('AUTO', 'MANUAL')")
        return value
