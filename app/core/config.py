from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Juntos Se Faz Payment API"
    app_env: str = "development"
    database_url: str = "sqlite:///./payments.db"

    juntos_base_url: str = "https://www.juntosefaz.com.br/gateway/api/v1"
    juntos_api_token: str = ""
    juntos_timeout_seconds: float = 10.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()