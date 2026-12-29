from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    log_level: str = "INFO"
    tombstone_retention_days: int | None = None
    # Suppression des comptes (pull auprès d'auth-service). Désactivée si l'une des deux manque.
    auth_service_url: str | None = None
    deletion_token: str | None = None

    model_config = {"env_file": ".env", "extra": "allow"}


settings = Settings()
