# coding: utf-8

from __future__ import annotations

from pydantic import BaseModel, StrictStr


class Error(BaseModel):
    """Error"""

    error: StrictStr

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "protected_namespaces": (),
    }
