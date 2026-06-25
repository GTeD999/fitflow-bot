from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Bot
    bot_token: str
    webhook_host: str = ""
    webhook_path: str = ""

    # Supabase / PostgreSQL
    database_url: str           # asyncpg — для приложения
    database_url_sync: str      # psycopg2 — для Alembic миграций

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # Celery
    celery_broker_url: str = "redis://redis:6379/1"
    celery_result_backend: str = "redis://redis:6379/2"

    # AI
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    # Admin dashboard
    admin_username: str = "admin"
    admin_password: str

    # App
    debug: bool = False

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
