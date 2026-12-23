import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.sessions import SessionData, SessionStore
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.redis import get_redis
from app.users.models import Role, User

DbDep = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_session_store(
    redis: Annotated[Redis, Depends(get_redis)], settings: SettingsDep
) -> SessionStore:
    return SessionStore(redis, settings)


SessionStoreDep = Annotated[SessionStore, Depends(get_session_store)]


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    role: Role
    display_name: str
    session_token: str


_UNAUTHENTICATED = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in.")


@dataclass(frozen=True)
class ActiveSession:
    token: str
    data: SessionData


async def get_active_session(
    request: Request, store: SessionStoreDep, settings: SettingsDep
) -> ActiveSession:
    token = request.cookies.get(settings.session_cookie_name)
    data = await store.get(token) if token else None
    if token is None or data is None:
        raise _UNAUTHENTICATED
    return ActiveSession(token, data)


ActiveSessionDep = Annotated[ActiveSession, Depends(get_active_session)]


async def _identity(
    db: AsyncSession, store: SessionStore, token: str, user_id: str, role: str
) -> CurrentUser:
    user = await db.get(User, uuid.UUID(user_id))
    if user is None or not user.is_active or user.role.value != role:
        await store.revoke(token)
        raise _UNAUTHENTICATED
    return CurrentUser(user.id, user.role, user.display_name, token)


async def get_current_user(
    session: ActiveSessionDep, db: DbDep, store: SessionStoreDep
) -> CurrentUser:
    return await _identity(db, store, session.token, session.data.user_id, session.data.role)


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


async def as_role(
    role: Role, user: CurrentUser, session: ActiveSession, db: AsyncSession, store: SessionStore
) -> CurrentUser | None:
    """The session's identity in `role`, if it has one. An ordinary session has exactly one
    identity; an open-demo visitor is both the demo patient and that patient's clinician."""
    if user.role is role:
        return user
    other = session.data.others.get(role.value)
    return await _identity(db, store, session.token, other, role.value) if other else None


def require_roles(*roles: Role) -> Callable[..., Awaitable[CurrentUser]]:
    async def dependency(
        user: CurrentUserDep, session: ActiveSessionDep, db: DbDep, store: SessionStoreDep
    ) -> CurrentUser:
        for role in roles:
            if identity := await as_role(role, user, session, db, store):
                return identity
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted.")

    return dependency


PatientUser = Annotated[CurrentUser, Depends(require_roles(Role.PATIENT))]
ClinicianUser = Annotated[CurrentUser, Depends(require_roles(Role.CLINICIAN))]
CarerUser = Annotated[CurrentUser, Depends(require_roles(Role.CARER))]
AdminUser = Annotated[CurrentUser, Depends(require_roles(Role.ADMIN))]
