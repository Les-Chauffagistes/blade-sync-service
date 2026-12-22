from fastapi import Security
from fastapi.security.api_key import APIKeyHeader

from app.auth import current_user_id, user_id_from_header
from app.models.extra_models import TokenModel
from settings import settings


api_key_header = APIKeyHeader(name="Authorization", auto_error=False)


async def get_token_authorization(authorization: str | None = Security(api_key_header)) -> TokenModel:
    user_id = user_id_from_header(authorization, settings.jwt_secret)
    current_user_id.set(user_id)
    return TokenModel(sub=user_id)
