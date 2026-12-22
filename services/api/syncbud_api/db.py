"""Database tables (SRS 9.1, M0 subset) and the user repository.

M0 creates only `users` and `onboarding_runs`; other tables arrive with their
milestones. Routes depend on the `UserRepository` protocol so unit tests can use
the in-memory implementation; the Postgres one is covered by integration tests.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from sqlalchemy import DateTime, ForeignKey, String, func, select, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UserKind = Literal["guest", "oauth"]


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    oauth_provider: Mapped[str | None] = mapped_column(String(32))
    oauth_sub: Mapped[str | None] = mapped_column(String(255))
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hosted_notes_opt_in: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OnboardingRunRow(Base):
    __tablename__ = "onboarding_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    step_timings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    skipped_steps: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    hobby_count: Mapped[int] = mapped_column(nullable=False)
    teach_plain: Mapped[bool] = mapped_column(nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@dataclass(slots=True)
class User:
    id: uuid.UUID
    kind: UserKind
    onboarding_completed_at: datetime | None = None
    hosted_notes_opt_in: bool = False  # ADR-008: off by default


@dataclass(slots=True)
class OnboardingRun:
    user_id: uuid.UUID
    step_timings: dict[str, int]
    skipped_steps: list[str]
    hobby_count: int
    teach_plain: bool
    completed: bool


class UserRepository(Protocol):
    async def create_guest(self) -> User: ...
    async def get(self, user_id: uuid.UUID) -> User | None: ...
    async def touch(self, user_id: uuid.UUID) -> None: ...
    async def record_onboarding(self, run: OnboardingRun) -> None: ...
    async def set_hosted_notes(self, user_id: uuid.UUID, on: bool) -> None: ...
    async def ping(self) -> bool: ...


@dataclass
class InMemoryUserRepository:
    users: dict[uuid.UUID, User] = field(default_factory=dict)
    runs: list[OnboardingRun] = field(default_factory=list)

    async def create_guest(self) -> User:
        user = User(id=uuid.uuid4(), kind="guest")
        self.users[user.id] = user
        return user

    async def get(self, user_id: uuid.UUID) -> User | None:
        return self.users.get(user_id)

    async def touch(self, user_id: uuid.UUID) -> None:
        return None

    async def record_onboarding(self, run: OnboardingRun) -> None:
        self.runs.append(run)
        if run.completed and (user := self.users.get(run.user_id)):
            user.onboarding_completed_at = user.onboarding_completed_at or datetime.now(UTC)

    async def set_hosted_notes(self, user_id: uuid.UUID, on: bool) -> None:
        if user := self.users.get(user_id):
            user.hosted_notes_opt_in = on

    async def ping(self) -> bool:
        return True


class PostgresUserRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def from_url(cls, url: str) -> PostgresUserRepository:
        return cls(create_async_engine(url, pool_size=5, max_overflow=5, pool_pre_ping=True))

    async def create_guest(self) -> User:
        row = UserRow(id=uuid.uuid4(), kind="guest")
        async with self._sessions.begin() as s:
            s.add(row)
        return User(id=row.id, kind="guest")

    async def get(self, user_id: uuid.UUID) -> User | None:
        async with self._sessions() as s:
            row = await s.scalar(select(UserRow).where(UserRow.id == user_id))
        if row is None or row.kind == "system":  # ADR-009: the seeder never signs in
            return None
        kind: UserKind = "oauth" if row.kind == "oauth" else "guest"
        return User(
            id=row.id,
            kind=kind,
            onboarding_completed_at=row.onboarding_completed_at,
            hosted_notes_opt_in=row.hosted_notes_opt_in,
        )

    async def touch(self, user_id: uuid.UUID) -> None:
        async with self._sessions.begin() as s:
            row = await s.get(UserRow, user_id)
            if row is not None:
                row.last_seen_at = datetime.now(UTC)

    async def record_onboarding(self, run: OnboardingRun) -> None:
        now = datetime.now(UTC)
        async with self._sessions.begin() as s:
            s.add(
                OnboardingRunRow(
                    id=uuid.uuid4(),
                    user_id=run.user_id,
                    step_timings=run.step_timings,
                    skipped_steps=run.skipped_steps,
                    hobby_count=run.hobby_count,
                    teach_plain=run.teach_plain,
                    completed_at=now if run.completed else None,
                )
            )
            if run.completed:
                row = await s.get(UserRow, run.user_id)
                if row is not None and row.onboarding_completed_at is None:
                    row.onboarding_completed_at = now

    async def set_hosted_notes(self, user_id: uuid.UUID, on: bool) -> None:
        async with self._sessions.begin() as s:
            row = await s.get(UserRow, user_id)
            if row is not None:
                row.hosted_notes_opt_in = on

    async def ping(self) -> bool:
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    async def dispose(self) -> None:
        await self._engine.dispose()
