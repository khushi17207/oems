"""Administrator sign-in and its history in the account_login table.

The dashboard is the only interface, and only administrators sign in to it
(rows of faculty_admin with role ADMIN). Faculty members and students are data
that the administrator manages; they do not sign in.

Every SIGN_IN and FAILED attempt is inserted into account_login; the trigger
trg_account_login_after_insert then sets faculty_admin.last_login_at.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import ADMIN, hash_password, verify_password
from app.db.engines import app_engine

STAFF = "STAFF"   # account_login.account_type of faculty_admin accounts

# verifying against a real hash keeps the response time similar for unknown users
_DUMMY_HASH = hash_password("timing-equaliser-0")


@dataclass(frozen=True)
class Client:
    """Where a request came from, stored with each event."""
    ip: str | None
    user_agent: str | None


_ACCOUNT = ("SELECT faculty_admin_id AS id, faculty_name AS name, username, email, password_hash, role "
            "FROM faculty_admin")


def _find(conn: Connection, identifier: str) -> dict | None:
    row = conn.execute(text(f"{_ACCOUNT} WHERE username = :ident OR email = :email"),
                       {"ident": identifier, "email": identifier.lower()}).mappings().first()
    return dict(row) if row else None


def user_payload(account: dict) -> dict:
    return {"id": account["id"], "role": account["role"], "name": account["name"],
            "username": account["username"], "email": account["email"]}


def record(conn: Connection, event: str, account_id: int | None, username: str, client: Client) -> None:
    conn.execute(text("INSERT INTO account_login (account_type, account_id, username, event, ip_address, user_agent) "
                      "VALUES (:type, :id, :username, :event, :ip, :ua)"),
                 {"type": STAFF, "id": account_id, "username": username[:255], "event": event,
                  "ip": client.ip, "ua": (client.user_agent or "")[:255] or None})


def sign_in(identifier: str, password: str, client: Client) -> dict:
    identifier = identifier.strip()
    with app_engine().connect() as conn, conn.begin():
        account = _find(conn, identifier)
        password_ok = verify_password(password, account["password_hash"] if account else _DUMMY_HASH)
        ok = account is not None and password_ok and account["role"] == ADMIN
        record(conn, "SIGN_IN" if ok else "FAILED", account["id"] if account else None, identifier, client)
    if account is not None and password_ok and not ok:
        raise ApiError(403, "admin_only", "Only administrators can sign in to the dashboard.")
    if not ok:
        raise ApiError(401, "invalid_credentials", "Incorrect username or password.")
    return user_payload(account)


def current_account(account_id: int) -> dict | None:
    with app_engine().connect() as conn:
        row = conn.execute(text(f"{_ACCOUNT} WHERE faculty_admin_id = :id AND role = :role"),
                           {"id": account_id, "role": ADMIN}).mappings().first()
    return user_payload(dict(row)) if row else None


def sign_in_options() -> dict:
    """Public data for the sign-in page: the first administrator as demo account (development only)."""
    settings = get_settings()
    if settings.app_env != "development":
        return {"demo_accounts": []}
    with app_engine().connect() as conn:
        rows = conn.execute(text("SELECT username, faculty_name AS name FROM faculty_admin WHERE role = :role "
                                 "ORDER BY faculty_admin_id LIMIT 1"), {"role": ADMIN}).mappings()
        demo = [{"username": r["username"], "label": r["name"], "password": settings.demo_password} for r in rows]
    return {"demo_accounts": demo}
