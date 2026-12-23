"""Open demo: a private, disposable practice world for every visitor.

A visitor gets their own patient ("Alex"), that patient's clinician and a few weeks of
made-up practice, so both sides of the app have something to show and nothing one visitor
does (or types) is ever seen by another. The answers are invented; their scores, error types
and levels come from the same scoring and progression code as real practice.
"""

import random
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.errors import classify_naming
from app.analysis.scoring import score_exercise
from app.clinical.models import ConstraintSet
from app.clinical.service import ConstraintSetIn, create_version
from app.clinicians.models import Clinician, PatientClinician
from app.exercises import generator
from app.exercises.models import Exercise, Stimulus
from app.exercises.types import CHOICE_TYPES, NAMING_FAMILY, ExerciseType, ResponseMode
from app.goals.models import TherapyGoal
from app.patients.models import Patient
from app.performance.models import PerformanceProfile
from app.performance.progression import apply_outcome, get_profile
from app.sessions.models import ExerciseResponse, PracticeSession
from app.sessions.service import exercise_rotation
from app.users.models import Role, User
from app.wellbeing.models import MoodCheckin

PATIENT_NAME = "Alex"
CLINICIAN_NAME = "Dr. Morgan Lee"
# Marks visitor accounts for `sweep`. ".invalid" can never be a real address (RFC 2606).
VISITOR_DOMAIN = "visitor.invalid"
# Not a valid Argon2 hash, so no password can ever sign in to a visitor account.
NO_PASSWORD = "!"  # noqa: S105

# One of each kind of exercise per session: a short session shows a visitor everything.
PLAN = ConstraintSetIn(
    allowed_exercise_types=[
        ExerciseType.PICTURE_NAMING,
        ExerciseType.WORD_RECOGNITION,
        ExerciseType.SENTENCE_COMPLETION,
        ExerciseType.SENTENCE_CONSTRUCTION,
        ExerciseType.PICTURE_DESCRIPTION,
        ExerciseType.CATEGORY_NAMING,
    ],
    allowed_response_modes=[ResponseMode.TEXT, ResponseMode.SPEECH],
    min_difficulty=1,
    max_difficulty=4,
    max_exercises_per_session=6,
    note="Demo plan",
)
# (days ago, chance of a right answer, how it felt). None today: that is for the visitor.
HISTORY = [
    (27, 0.45, "too_hard"),
    (25, 0.50, "too_hard"),
    (22, 0.50, None),
    (20, 0.55, "just_right"),
    (18, 0.60, "just_right"),
    (15, 0.60, None),
    (13, 0.65, "just_right"),
    (11, 0.70, "just_right"),
    (8, 0.75, "just_right"),
    (6, 0.75, "just_right"),
    (4, 0.80, None),
    (3, 0.85, "just_right"),
    (2, 0.85, "just_right"),
    (1, 0.90, "too_easy"),
]
MOODS = {8: "okay", 6: "good", 4: "low", 3: "okay", 2: "good", 1: "good"}
WORDS_PER_LEVEL = 4  # few enough that words come back, so "words learned" has a story


async def open_visitor(db: AsyncSession) -> tuple[User, User]:
    """Create one visitor's patient and clinician. Returns their two users."""
    tag = uuid.uuid4().hex
    patient_user, clinician_user = (
        User(
            id=uuid.uuid4(),
            email=f"{role.value}-{tag}@{VISITOR_DOMAIN}",
            role=role,
            display_name=name,
            password_hash=NO_PASSWORD,
        )
        for role, name in ((Role.PATIENT, PATIENT_NAME), (Role.CLINICIAN, CLINICIAN_NAME))
    )
    db.add_all([patient_user, clinician_user])
    await db.flush()
    now = datetime.now(UTC)
    started = now - timedelta(days=HISTORY[0][0] + 1)
    patient = Patient(id=uuid.uuid4(), user_id=patient_user.id, created_at=started)
    clinician = Clinician(id=uuid.uuid4(), user_id=clinician_user.id)
    db.add_all([patient, clinician])
    await db.flush()
    db.add(PatientClinician(patient_id=patient.id, clinician_id=clinician.id))

    plan = await create_version(db, patient.id, PLAN, clinician_user.id, created_at=started)
    db.add_all(
        TherapyGoal(patient_id=patient.id, created_by=clinician_user.id, kind=kind, target=target)
        for kind, target in (("practice_days", 4), ("name_words", 12))
    )
    db.add_all(
        MoodCheckin(patient_id=patient.id, day=(now - timedelta(days=ago)).date(), mood=mood)
        for ago, mood in MOODS.items()
    )
    await _add_history(db, patient.id, plan, now)
    await db.commit()
    return patient_user, clinician_user


async def _add_history(
    db: AsyncSession, patient_id: uuid.UUID, plan: ConstraintSet, now: datetime
) -> None:
    rng = random.Random(7)  # noqa: S311 - the same story for every visitor, not security
    library = list(
        await db.scalars(
            select(Stimulus)
            .where(Stimulus.is_active, Stimulus.owner_patient_id.is_(None))
            .order_by(Stimulus.slug)
        )
    )
    used: list[uuid.UUID] = []
    sessions, exercises, responses = [], [], []
    for ago, chance, felt in HISTORY:
        at = now - timedelta(days=ago)
        session = PracticeSession(
            id=uuid.uuid4(),
            patient_id=patient_id,
            status="completed",
            planned_exercises=plan.max_exercises_per_session,
            started_at=at,
            difficulty_rating=felt,
        )
        sessions.append(session)
        for position in range(1, plan.max_exercises_per_session + 1):
            exercise_type = exercise_rotation(plan, position)[0]
            profile = await get_profile(db, patient_id, exercise_type, plan)
            stim = _pick(library, exercise_type, profile, plan, used)
            used.append(stim.id)
            options = _options(library, stim, rng) if exercise_type in CHOICE_TYPES else None
            proposal = generator.build(
                exercise_type,
                stim,
                generator.allowed_modes(plan, exercise_type),
                "rule",
                options=options,
            )
            answer = _answer(proposal, stim, library, rng.random() < chance, rng)
            result = score_exercise(exercise_type, answer, proposal.expected)
            analysis: dict[str, object] = {
                "method": "rules-v2",
                "match_type": result.match_type,
                "matched": result.matched,
                "similarity": result.similarity,
                "hints_used": 0,
                **result.details,
            }
            if exercise_type in NAMING_FAMILY:
                analysis["error_type"] = classify_naming(
                    answer,
                    proposal.expected["target"],
                    proposal.expected["accepted_answers"],
                    result.outcome,
                )
            apply_outcome(profile, result.outcome, plan)
            latency = int(rng.uniform(0.8, 1.2) * (14000 - 8000 * chance))
            issued, at = at, at + timedelta(milliseconds=latency, seconds=8)
            exercise = Exercise(
                id=uuid.uuid4(),
                session_id=session.id,
                patient_id=patient_id,
                constraint_set_id=plan.id,
                position=position,
                exercise_type=exercise_type,
                difficulty=proposal.difficulty,
                response_modes=proposal.response_modes,
                stimulus_id=stim.id,
                content=proposal.content,
                expected=proposal.expected,
                source=proposal.source,
                generator_version=proposal.generator_version,
                status="skipped" if result.outcome == "skipped" else "answered",
                issued_at=issued,
            )
            exercises.append(exercise)
            responses.append(
                ExerciseResponse(
                    exercise_id=exercise.id,
                    patient_id=patient_id,
                    mode=ResponseMode.TEXT,
                    text=answer,
                    outcome=result.outcome,
                    score=result.score,
                    analysis=analysis,
                    latency_ms=latency,
                    created_at=at,
                )
            )
        session.completed_at = at
    # Parents first: these models have foreign keys but no ORM relationships to order by.
    for rows in (sessions, exercises, responses):
        db.add_all(rows)
        await db.flush()


def _pick(
    library: list[Stimulus],
    exercise_type: str,
    profile: PerformanceProfile,
    plan: ConstraintSet,
    used: list[uuid.UUID],
) -> Stimulus:
    """The least recently practised picture at the level nearest the patient's own."""
    fits = [
        s
        for s in library
        if exercise_type in s.exercise_types
        and plan.min_difficulty <= s.difficulty <= plan.max_difficulty
    ]
    if not fits:
        raise generator.NoSafeExercise(f"no picture for {exercise_type}")
    level = min({s.difficulty for s in fits}, key=lambda d: (abs(d - profile.target_difficulty), d))
    pool = [s for s in fits if s.difficulty == level][:WORDS_PER_LEVEL]
    last = {stim_id: i for i, stim_id in enumerate(used)}
    return min(pool, key=lambda s: last.get(s.id, -1))


def _group(stim: Stimulus) -> str | None:
    return (stim.task or {}).get("group")


def _options(library: list[Stimulus], stim: Stimulus, rng: random.Random) -> list[Stimulus]:
    avoid = {_group(stim), None, *generator.CLOSE_GROUPS.get(_group(stim) or "", set())}
    others = [s for s in library if _group(s) not in avoid and s.target != stim.target]
    options = [stim, *rng.sample(others, generator.CHOICES - 1)]
    rng.shuffle(options)
    return options


def _answer(
    proposal: generator.Proposal,
    stim: Stimulus,
    library: list[Stimulus],
    right: bool,
    rng: random.Random,
) -> str | None:
    """What Alex wrote: right, or wrong in a way people with aphasia are."""
    kind = proposal.exercise_type
    if kind == ExerciseType.PICTURE_DESCRIPTION:
        terms = [c["terms"][0] for c in proposal.expected["concepts"]]
        return " ".join(terms if right else terms[:1])
    if kind == ExerciseType.SENTENCE_CONSTRUCTION:
        return stim.target if right else " ".join(proposal.content["words"])
    if right:
        return stim.target
    if kind in CHOICE_TYPES:
        words = [o["word"] for o in proposal.content["options"]]
        return rng.choice([w for w in words if w != stim.target])
    related = [
        s.target for s in library if _group(s) and _group(s) == _group(stim) and s is not stim
    ]
    slip = "".join(c for i, c in enumerate(stim.target) if i != 1)  # "table" -> "tble"
    # A related word, a slip in the word, or no answer ("I'm not sure").
    return rng.choice([*([rng.choice(related)] * 2 if related else []), slip, None])


async def sweep(db: AsyncSession, lifetime_seconds: int) -> int:
    """Delete visitors whose session is over for certain, with everything they did."""
    cutoff = datetime.now(UTC) - timedelta(seconds=lifetime_seconds) - timedelta(hours=1)
    ids = list(
        await db.scalars(
            select(User.id).where(
                User.email.endswith(f"@{VISITOR_DOMAIN}"), User.created_at < cutoff
            )
        )
    )
    if ids:
        # Everything a visitor did hangs off their patient row and goes with it.
        await db.execute(delete(Patient).where(Patient.user_id.in_(ids)))
        await db.execute(delete(Clinician).where(Clinician.user_id.in_(ids)))
        await db.execute(delete(User).where(User.id.in_(ids)))
        await db.commit()
    return len(ids)
