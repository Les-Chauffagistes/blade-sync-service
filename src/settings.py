from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Construite par docker-entrypoint.sh à partir de DB_USER / DB_HOST / DB_NAME et du secret db_password
    database_url: str
    log_level: str = "INFO"

    model_config = {"env_file": ".env", "extra": "allow"}


settings = Settings()
