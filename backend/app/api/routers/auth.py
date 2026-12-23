"""Administrator sign-in and the current account.

Only administrators sign in; every attempt is stored in account_login.
"""

from fastapi import APIRouter, Depends, Request

from app.api.deps import CurrentUser, require_admin
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.ratelimit import RateLimiter
from app.core.security import create_access_token
from app.schemas.auth import LoginRequest
from app.services import accounts

router = APIRouter(prefix="/api/auth", tags=["auth"])
login_limiter = RateLimiter(get_settings().login_rate_limit_per_minute)


@router.get("/options")
def options():
    """Public: the demo administrator account for the sign-in page (development only)."""
    return accounts.sign_in_options()


@router.post("/login")
def login(body: LoginRequest, request: Request):
    client = accounts.Client(ip=request.client.host if request.client else None,
                             user_agent=request.headers.get("user-agent"))
    login_limiter.check(f"{client.ip}:{body.username.lower()}")
    user = accounts.sign_in(body.username, body.password, client)
    token, expires_in = create_access_token(user["id"], user["role"], user["name"])
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in, "user": user}


@router.get("/me")
def me(current: CurrentUser = Depends(require_admin)):
    user = accounts.current_account(current.id)
    if user is None:
        raise ApiError(401, "unauthorized", "Account no longer exists.")
    return user
