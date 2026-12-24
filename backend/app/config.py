from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/portal"
    jwt_secret: str  # required: no default so it can never ship with a known secret
    access_minutes: int = 15
    refresh_days: int = 7
    cookie_secure: bool = True
    upload_dir: str = "/app/uploads"
    max_upload_bytes: int = 10 * 1024 * 1024


settings = Settings()
