import asyncio
import logging

from fastapi import HTTPException

from app.apis.health_api_base import BaseHealthApi
from app.container import get_container

logger = logging.getLogger(__name__)

DB_CHECK_TIMEOUT_S = 3


class HealthApi(BaseHealthApi):
    async def get_health(self) -> None:
        try:
            await asyncio.wait_for(get_container().db.query_raw("SELECT 1"), DB_CHECK_TIMEOUT_S)
        except Exception:
            logger.exception("Health check : base de données injoignable")
            raise HTTPException(status_code=503, detail="Database unavailable")

    async def head_health(self) -> None:
        return None
