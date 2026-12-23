"""Entry to the open demo: visitors start at once, without an account (see app.demo.service)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from redis.asyncio import Redis

from app.audit import service as audit
from app.auth.deps import DbDep, SessionStoreDep, SettingsDep
from app.auth.rate_limit import within_limit
from app.auth.router import MeOut, client_ip, set_session_cookie
from app.core.redis import get_redis
from app.demo import service
from app.users.models import Role

router = APIRouter(prefix="/demo", tags=["demo"])

# Generous per address, because a whole class may share one; the second is for the site.
MAX_PER_IP, MAX_TOTAL, WINDOW_S = 60, 600, 60 * 60


class DemoStatus(BaseModel):
    open: bool


@router.get("", response_model=DemoStatus)
async def demo_status(settings: SettingsDep) -> DemoStatus:
    return DemoStatus(open=settings.open_demo)


@router.post("", response_model=MeOut)
async def open_demo(
    request: Request,
    response: Response,
    db: DbDep,
    store: SessionStoreDep,
    settings: SettingsDep,
    redis: Annotated[Redis, Depends(get_redis)],
) -> MeOut:
    if not settings.open_demo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    if token := request.cookies.get(settings.session_cookie_name):
        current = await store.get(token)
        if current and current.others:  # a second tab or a reload: keep their practice
            return MeOut(
                id=current.user_id, role=Role.PATIENT, display_name=service.PATIENT_NAME, demo=True
            )
        await store.revoke(token)
    ip = client_ip(request, settings)
    if not await within_limit(redis, f"demo:ip:{ip}", MAX_PER_IP, WINDOW_S) or not (
        await within_limit(redis, "demo:all", MAX_TOTAL, WINDOW_S)
    ):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "The demo is very busy right now. Please try again in a few minutes.",
        )
    patient, clinician = await service.open_visitor(db)
    token = await store.create(
        patient.id, Role.PATIENT.value, others={Role.CLINICIAN.value: str(clinician.id)}
    )
    set_session_cookie(response, settings, token)
    await audit.record(db, "demo.opened", "success", actor_user_id=patient.id)
    return MeOut(
        id=str(patient.id), role=patient.role, display_name=patient.display_name, demo=True
    )
