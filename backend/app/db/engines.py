"""Database engine for the API.

The API connects as the least-privileged account oems_app (SELECT, INSERT,
UPDATE, DELETE, EXECUTE on the OEMS database only). The frontend never
connects to MySQL; only this server-side engine does.
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine

from app.core.config import Settings, get_settings


def mysql_url(user: str, password: str, database: str | None, settings: Settings) -> URL:
    return URL.create("mysql+pymysql", username=user, password=password,
                      host=settings.db_host, port=settings.db_port, database=database,
                      query={"charset": "utf8mb4"})


@lru_cache
def app_engine() -> Engine:
    s = get_settings()
    return create_engine(
        mysql_url(s.db_app_user, s.db_app_password.get_secret_value(), s.db_name, s),
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_timeout=10,
        connect_args={"connect_timeout": 5, "read_timeout": 30, "write_timeout": 30},
    )


def dispose_all() -> None:
    if app_engine.cache_info().currsize:
        app_engine().dispose()
