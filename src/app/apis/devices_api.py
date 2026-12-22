# coding: utf-8

from typing import Dict, List  # noqa: F401
import importlib
import pkgutil

from app.apis.devices_api_base import BaseDevicesApi
import app.impl

from fastapi import (  # noqa: F401
    APIRouter,
    Body,
    Cookie,
    Depends,
    Form,
    Header,
    HTTPException,
    Path,
    Query,
    Response,
    Security,
    status,
)

from app.models.extra_models import TokenModel  # noqa: F401
from app.models.error import Error
from app.models.sync_state import SyncState
from app.security_api import get_token_authorization

router = APIRouter()

ns_pkg = app.impl
for _, name, _ in pkgutil.iter_modules(ns_pkg.__path__, ns_pkg.__name__ + "."):
    importlib.import_module(name)


@router.get(
    "/v1/devices",
    responses={
        200: {"model": SyncState, "description": "État complet"},
        401: {"description": "Non authentifié"},
        429: {"description": "Trop de requêtes"},
    },
    tags=["devices"],
    summary="État de synchronisation complet du compte (pierres tombales comprises)",
    response_model_by_alias=True,
)
async def get_devices(
    token_authorization: TokenModel = Security(
        get_token_authorization
    ),
) -> SyncState:
    if not BaseDevicesApi.subclasses:
        raise HTTPException(status_code=500, detail="Not implemented")
    return await BaseDevicesApi.subclasses[0]().get_devices()


@router.post(
    "/v1/devices",
    responses={
        200: {"model": SyncState, "description": "État fusionné et complet"},
        400: {"model": Error, "description": "Corps invalide ou limite par compte dépassée"},
        401: {"description": "Non authentifié"},
        413: {"description": "Corps de plus de 1 Mio"},
        429: {"description": "Trop de requêtes"},
    },
    tags=["devices"],
    summary="Fusionne l'état envoyé (complet ou partiel) avec l'état stocké et renvoie l'état fusionné",
    response_model_by_alias=True,
)
async def post_devices(
    sync_state: SyncState = Body(None, description=""),
    token_authorization: TokenModel = Security(
        get_token_authorization
    ),
) -> SyncState:
    """Fusion élément par élément (spec de synchronisation, §5), commutative, associative et idempotente. Un élément absent du corps n&#39;est jamais supprimé. Un POST rejeté ne modifie rien. """
    if not BaseDevicesApi.subclasses:
        raise HTTPException(status_code=500, detail="Not implemented")
    return await BaseDevicesApi.subclasses[0]().post_devices(sync_state)
