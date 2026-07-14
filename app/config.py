from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://dockdeploy:dockdeploy@localhost:5432/dockdeploy"
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 20
    refresh_token_expire_days: int = 30

    model_config = SettingsConfigDict(env_file=".env", env_prefix="DOCKDEPLOY_")


settings = Settings()
