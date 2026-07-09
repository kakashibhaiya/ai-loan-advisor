"""FastAPI dependencies: authentication + service injection.

Centralising these keeps routes thin and makes the auth boundary explicit and testable.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.exceptions import AuthError
from app.services.llm import LLMService
from app.services.store import SessionRepository, get_repository

# Standard bearer scheme — surfaces the Authorize button in /docs and returns 403/401.
_bearer = HTTPBearer(auto_error=True)

SettingsDep = Annotated[Settings, Depends(get_settings)]
RepositoryDep = Annotated[SessionRepository, Depends(get_repository)]


def get_llm_service(settings: SettingsDep) -> LLMService:
    return LLMService(settings)


LLMServiceDep = Annotated[LLMService, Depends(get_llm_service)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
    repo: RepositoryDep,
) -> str:
    """Resolve the caller's ``user_id`` from the bearer token, or raise AuthError.

    Every data endpoint depends on this, so no handler ever trusts a user id from the
    request body — it always comes from the authenticated token.
    """
    user_id = repo.user_for_token(credentials.credentials)
    if not user_id:
        raise AuthError("Invalid or expired session token")
    return user_id


CurrentUser = Annotated[str, Depends(get_current_user)]
