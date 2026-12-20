import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Local development convenience: read ../.env (Docker passes env vars directly)."""
    env_file = BACKEND_DIR.parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


class Settings:
    database_url: str = os.getenv("DATABASE_URL") or f"sqlite:///{(BACKEND_DIR / 'cinematch.db').as_posix()}"
    artifacts_dir: Path = Path(os.getenv("ARTIFACTS_DIR") or BACKEND_DIR / "artifacts")
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-only-secret-change-me-0123456789")
    jwt_expire_hours: int = int(os.getenv("JWT_EXPIRE_HOURS", "72"))
    admin_username: str = os.getenv("ADMIN_USERNAME", "admin")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "")
    demo_username: str = os.getenv("DEMO_USERNAME", "demo")
    demo_password: str = os.getenv("DEMO_PASSWORD", "")
    cors_origins: list[str] = [o for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o]


settings = Settings()
