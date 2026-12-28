"""FastAPI dependencies for Supabase-authenticated requests."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase_auth.errors import AuthApiError

from app.database.supabase import create_user_client

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: uuid.UUID
    email: str


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_access_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    if credentials is None:
        raise _unauthorized()
    return credentials.credentials


async def get_current_user(
    access_token: str = Depends(get_access_token),
) -> CurrentUser:
    client = await create_user_client(access_token)
    try:
        user_response = await client.auth.get_user(access_token)
    except AuthApiError as exc:
        raise _unauthorized("Invalid or expired authentication token") from exc

    if user_response is None or user_response.user is None:
        raise _unauthorized("Invalid or expired authentication token")

    user = user_response.user
    if user.email is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An email address is required",
        )

    return CurrentUser(id=uuid.UUID(user.id), email=user.email)
