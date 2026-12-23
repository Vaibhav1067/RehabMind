"""Open demo: no sign-in, both sides in one session, and visitors kept apart."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.demo import router as demo_router
from app.demo import service
from app.exercises.models import Exercise
from app.sessions.models import ExerciseResponse, PracticeSession
from app.users.models import Role, User
from tests.conftest import assign, create_user, login, make_client, patient_id

DEMO = "/api/v1/demo"


@pytest.fixture
def open_demo(monkeypatch):
    monkeypatch.setattr(get_settings(), "open_demo", True)


async def visitor():
    client = make_client()
    r = await client.post(DEMO)
    assert r.status_code == 200, r.text
    return client


async def test_closed_by_default(client):
    assert (await client.get(DEMO)).json() == {"open": False}
    assert (await client.post(DEMO)).status_code == 404
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_visitor_uses_both_sides_without_signing_in(open_demo):
    c = await visitor()
    me = (await c.get("/api/v1/auth/me")).json()
    assert (me["role"], me["display_name"], me["demo"]) == ("patient", "Alex", True)
    other = (await c.get("/api/v1/auth/me", params={"view": "clinician"})).json()
    assert (other["role"], other["display_name"]) == ("clinician", "Dr. Morgan Lee")

    patients = (await c.get("/api/v1/clinicians/me/patients")).json()
    assert [p["display_name"] for p in patients] == ["Alex"]
    pid = patients[0]["id"]
    for path in ("overview", "trends", "words", "sessions", "constraints", "goals"):
        r = await c.get(f"/api/v1/patients/{pid}/{path}")
        assert r.status_code == 200 and r.json(), path


async def test_what_the_patient_does_shows_on_the_clinician_side(open_demo):
    c = await visitor()
    pid = (await c.get("/api/v1/clinicians/me/patients")).json()[0]["id"]

    async def sessions() -> int:
        return (await c.get(f"/api/v1/patients/{pid}/sessions")).json()["total"]

    before = await sessions()
    state = (await c.post("/api/v1/practice/sessions")).json()
    ex = state["exercise"]
    r = await c.post(f"/api/v1/practice/exercises/{ex['id']}/responses", json={"text": "cup"})
    assert r.status_code == 200, r.text
    assert await sessions() == before + 1


async def test_demo_gives_no_admin_or_family_access(open_demo):
    c = await visitor()
    assert (await c.get("/api/v1/admin/users")).status_code == 403
    assert (await c.get("/api/v1/carers/me/patients")).status_code in (403, 404)
    # Asking for a view the session does not have changes nothing.
    assert (await c.get("/api/v1/auth/me", params={"view": "admin"})).json()["role"] == "patient"


async def test_visitors_cannot_see_each_other_or_real_accounts(open_demo):
    a, b = await visitor(), await visitor()
    theirs = (await b.get("/api/v1/clinicians/me/patients")).json()[0]["id"]
    real = await create_user("p@x.org", Role.PATIENT)
    for pid in (theirs, await patient_id(real)):
        assert (await a.get(f"/api/v1/patients/{pid}/overview")).status_code == 404
        assert (await a.get(f"/api/v1/patients/{pid}")).status_code == 404


async def test_ordinary_sessions_still_have_one_role(open_demo, client):
    patient, clinician = (
        await create_user("p@x.org", Role.PATIENT),
        await create_user("c@x.org", Role.CLINICIAN),
    )
    await assign(patient, clinician)
    await login(client, "p@x.org")
    assert (await client.get("/api/v1/clinicians/me/patients")).status_code == 403
    me = (await client.get("/api/v1/auth/me", params={"view": "clinician"})).json()
    assert (me["role"], me["demo"]) == ("patient", False)


async def test_reopening_keeps_the_same_visitor(open_demo):
    c = await visitor()
    first = (await c.get("/api/v1/auth/me")).json()["id"]
    assert (await c.post(DEMO)).json()["id"] == first
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(User)) == 2


async def test_opening_is_rate_limited(open_demo, monkeypatch):
    monkeypatch.setattr(demo_router, "MAX_PER_IP", 1)
    await visitor()
    r = await make_client().post(DEMO)
    assert r.status_code == 429 and "busy" in r.json()["detail"]


async def test_visitor_accounts_have_no_password(open_demo, client):
    await visitor()
    async with SessionLocal() as db:
        email = await db.scalar(select(User.email).where(User.role == Role.PATIENT))
    assert (await login(client, email, service.NO_PASSWORD)).status_code == 401


async def test_sweep_deletes_only_old_visitors(open_demo):
    old, fresh = await visitor(), await visitor()
    # Leave an AI log and an open session behind too: every kind of row must go.
    await old.post("/api/v1/practice/sessions")
    old_id = (await old.get("/api/v1/auth/me")).json()["id"]
    old_clinician = (await old.get("/api/v1/auth/me?view=clinician")).json()["id"]
    real = await create_user("p@x.org", Role.PATIENT)
    long_ago = datetime.now(UTC) - timedelta(days=3)
    async with SessionLocal() as db:
        await db.execute(
            update(User)
            .where(User.id.in_([old_id, old_clinician, real.id]))
            .values(created_at=long_ago)
        )
        await db.commit()
        assert await service.sweep(db, 12 * 60 * 60) == 2
        assert await db.scalar(select(func.count()).select_from(User)) == 3
        assert await db.scalar(select(func.count()).select_from(PracticeSession)) == len(
            service.HISTORY
        )
    assert (await old.get("/api/v1/auth/me")).status_code == 401
    assert (await fresh.get("/api/v1/auth/me")).status_code == 200


async def test_history_tells_a_story_of_progress(open_demo):
    await visitor()
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(ExerciseResponse.outcome, Exercise.exercise_type)
                .join(Exercise, Exercise.id == ExerciseResponse.exercise_id)
                .order_by(ExerciseResponse.created_at)
            )
        ).all()
    assert len(rows) == len(service.HISTORY) * service.PLAN.max_exercises_per_session
    right = [o == "correct" for o, _ in rows]
    half = len(right) // 2
    assert sum(right[half:]) > sum(right[:half])
    assert {t for _, t in rows} == {t.value for t in service.PLAN.allowed_exercise_types}
