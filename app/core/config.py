from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Pagsmile Payment API"
    app_env: str = "development"
    database_url: str = "sqlite:///./payments.db"

    pagsmile_base_url: str = "https://gateway-test.pagsmile.com"
    pagsmile_app_id: str = ""
    pagsmile_security_key: str = ""
    pagsmile_timeout_seconds: float = 10.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()