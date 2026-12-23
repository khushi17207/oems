"""Application settings, loaded from environment variables / the project .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATABASE_DIR = PROJECT_ROOT / "database"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", PROJECT_ROOT / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"

    # --- MySQL server -------------------------------------------------------
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_name: str = "oems_db"
    # host part of the MySQL account created by init_db.py ('localhost' or '%')
    db_account_host: str = "localhost"

    # administrator: used ONLY by scripts/init_db.py and the test suite, never by the API
    mysql_admin_user: str = "root"
    mysql_admin_password: SecretStr = SecretStr("")

    # least-privilege account used by the API
    db_app_user: str = "oems_app"
    db_app_password: SecretStr = SecretStr("change_me_app_1")

    # --- auth ---------------------------------------------------------------
    jwt_secret: SecretStr = SecretStr("dev-only-secret-change-me-please-32chars")
    jwt_expire_minutes: int = 240
    login_rate_limit_per_minute: int = 10

    # --- HTTP ---------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    max_request_bytes: int = 256 * 1024

    # --- dashboard ------------------------------------------------------------
    max_page_size: int = 200
    fk_option_limit: int = 100     # foreign-key dropdowns larger than this get a search box

    # --- SQL data files (database/students.sql, faculty.sql, dml_log.sql) ----
    sql_files_enabled: bool = True
    sql_files_dir: Path | None = None   # default: the project's database/ folder

    @property
    def sql_files_path(self) -> Path:
        return self.sql_files_dir or DATABASE_DIR

    # --- data -----------------------------------------------------------------
    # password of the seeded demo accounts; shown on the sign-in page only when APP_ENV=development
    demo_password: str = "Password@123"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("db_name")
    @classmethod
    def _safe_db_name(cls, value: str) -> str:
        # the database name is interpolated into DDL by init_db.py, so restrict it
        if not value.replace("_", "").isalnum():
            raise ValueError("database names may contain only letters, digits and underscores")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
