import os
from functools import lru_cache
from pathlib import Path


def _normalize(url: str) -> str:
    """Accept the URLs Neon/Render/Heroku give you and point SQLAlchemy at psycopg 3."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Settings:
    def __init__(self) -> None:
        self.env = os.getenv("ENV", "development")
        self.database_url = _normalize(os.getenv("DATABASE_URL", "sqlite:///./promise_keeper.db"))
        self.secret_key = os.getenv("SECRET_KEY", "dev-insecure-change-me-dev-insecure-change-me")
        self.auto_migrate = os.getenv("AUTO_MIGRATE", "1") != "0"
        self.token_hours = int(os.getenv("TOKEN_HOURS", "720"))
        self.pbkdf2_iterations = int(os.getenv("PBKDF2_ITERATIONS", "600000"))
        self.cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
        self.frontend_url = os.getenv("FRONTEND_URL", "").rstrip("/")
        self.reset_token_minutes = int(os.getenv("RESET_TOKEN_MINUTES", "30"))
        self.smtp_host = os.getenv("SMTP_HOST", "")
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_user = os.getenv("SMTP_USER", "")
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.smtp_from = os.getenv("SMTP_FROM", "")
        self.smtp_starttls = os.getenv("SMTP_STARTTLS", "1") != "0"
        self.vapid_public_key = os.getenv("VAPID_PUBLIC_KEY", "")
        self.vapid_private_key = os.getenv("VAPID_PRIVATE_KEY", "")
        self.vapid_claim_email = os.getenv("VAPID_CLAIM_EMAIL", "")
        self.turn_urls = [v.strip() for v in os.getenv("TURN_URLS", "").split(",") if v.strip()]
        self.turn_username = os.getenv("TURN_USERNAME", "")
        self.turn_credential = os.getenv("TURN_CREDENTIAL", "")
        self.admin_emails = {v.strip().lower() for v in os.getenv("ADMIN_EMAILS", "").split(",") if v.strip()}
        default_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        self.frontend_dir = Path(os.getenv("FRONTEND_DIR", str(default_dir)))


@lru_cache
def get_settings() -> Settings:
    return Settings()
