from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    books_dir: Path = Path("/data/books")
    log_level: str = "INFO"
    max_asset_bytes: int = 10 * 1024 * 1024
    max_epub_bytes: int = 500 * 1024 * 1024
    asset_ttl_seconds: int = 7 * 24 * 3600


settings = Settings()
