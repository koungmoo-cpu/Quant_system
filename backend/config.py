from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    model_config = {"extra": "ignore", "env_file": ".env"}
    app_name: str = "AI Stock Trading System"
    google_genai_api_key: str = ""
    api_write_key: str = ""
    cron_secret: str = ""
    admin_api_key: str = ""

settings = Settings()
