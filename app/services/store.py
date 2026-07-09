"""Session & conversation storage — repository pattern.

An abstract :class:`SessionRepository` defines the contract; :class:`InMemoryRepository`
is the prototype implementation. Swapping in Redis/Postgres later means writing one new
class, not touching the API layer.

Data isolation: all state is keyed by ``user_id`` and every accessor takes the user id, so
one user can never read another's profile or chat history.
"""

from __future__ import annotations

import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.schemas.models import RecommendationResponse


@dataclass
class UserState:
    profile: dict | None = None
    recommendation: RecommendationResponse | None = None
    history: list[dict] = field(default_factory=list)


class SessionRepository(ABC):
    """Contract for session/conversation persistence."""

    @abstractmethod
    def create_session(self, user_id: str) -> str: ...

    @abstractmethod
    def user_for_token(self, token: str) -> str | None: ...

    @abstractmethod
    def get_state(self, user_id: str) -> UserState: ...

    @abstractmethod
    def set_recommendation(self, user_id: str, profile: dict, rec: RecommendationResponse) -> None: ...

    @abstractmethod
    def append_history(self, user_id: str, role: str, content: str) -> None: ...


class InMemoryRepository(SessionRepository):
    """Thread-safe in-memory implementation for the prototype (resets on restart)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[str, str] = {}
        self._users: dict[str, UserState] = {}

    def create_session(self, user_id: str) -> str:
        token = "sess_" + uuid.uuid4().hex
        with self._lock:
            self._tokens[token] = user_id
            self._users.setdefault(user_id, UserState())
        return token

    def user_for_token(self, token: str) -> str | None:
        with self._lock:
            return self._tokens.get(token)

    def get_state(self, user_id: str) -> UserState:
        with self._lock:
            return self._users.setdefault(user_id, UserState())

    def set_recommendation(self, user_id: str, profile: dict, rec: RecommendationResponse) -> None:
        with self._lock:
            state = self._users.setdefault(user_id, UserState())
            state.profile = profile
            state.recommendation = rec

    def append_history(self, user_id: str, role: str, content: str) -> None:
        with self._lock:
            state = self._users.setdefault(user_id, UserState())
            state.history.append({"role": role, "content": content})


# Prototype singleton. In production this would be provided by the app lifespan / DI container.
_repository: SessionRepository = InMemoryRepository()


def get_repository() -> SessionRepository:
    return _repository
