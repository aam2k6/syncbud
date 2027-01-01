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


MERGE_HOBBY_CAP = 10  # syncbud_core.profile.service.MAX_ACTIVE

# Every column that references users(id): the merge moves them all, so tables added later
# (mappings, reports) are merged without changing this code.
_USER_REFS = """
SELECT cl.relname, att.attname
FROM pg_constraint c
JOIN pg_class cl ON cl.oid = c.conrelid
JOIN pg_namespace n ON n.oid = cl.relnamespace
JOIN LATERAL unnest(c.conkey) AS k(attnum) ON true
JOIN pg_attribute att ON att.attrelid = c.conrelid AND att.attnum = k.attnum
WHERE c.contype = 'f' AND c.confrelid = 'users'::regclass AND n.nspname = current_schema()
ORDER BY 1, 2
"""

# A guest hobby the account already has is kept but removed: the same L1 node, or the same name
# unless both are known to be different items (chess the game, Chess the musical; D-116).
_DEDUPE_HOBBIES = """
UPDATE user_hobbies g SET removed_at = now(), updated_at = now()
WHERE g.user_id = :guest AND g.removed_at IS NULL AND EXISTS (
    SELECT 1 FROM user_hobbies a
    WHERE a.user_id = :account AND a.removed_at IS NULL
      AND (a.node_path[2] = g.node_path[2] OR (lower(a.label) = lower(g.label) AND NOT EXISTS (
        SELECT 1 FROM hobby_nodes an, hobby_nodes gn
        WHERE an.id = a.node_path[2] AND gn.id = g.node_path[2]
          AND an.wikidata_qid <> gn.wikidata_qid))))
"""

# The guest's other hobbies go after the account's; past the cap they are kept but removed.
_PLACE_HOBBIES = """
WITH acc AS (
    SELECT count(*) AS n, coalesce(max(position) + 1, 0) AS next
    FROM user_hobbies WHERE user_id = :account AND removed_at IS NULL),
ranked AS (
    SELECT id, row_number() OVER (ORDER BY position, created_at) - 1 AS r
    FROM user_hobbies WHERE user_id = :guest AND removed_at IS NULL)
UPDATE user_hobbies h SET
    position = acc.next + ranked.r,
    removed_at = CASE WHEN acc.n + ranked.r >= :cap THEN now() END,
    updated_at = now()
FROM acc, ranked WHERE h.id = ranked.id
"""


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def merged_flags(account: User, guest: User) -> tuple[datetime | None, bool]:
    """FR-ONB-3: a finished onboarding on either side counts (the earlier time). ADR-008: the
    online-AI opt-in stays on only if both had it on (never switched on by a merge)."""
    done = [t for t in (account.onboarding_completed_at, guest.onboarding_completed_at) if t]
    return (min(done) if done else None), account.hosted_notes_opt_in and guest.hosted_notes_opt_in


class UserRepository(Protocol):
    async def create_guest(self) -> User: ...
    async def get(self, user_id: uuid.UUID) -> User | None: ...
    async def touch(self, user_id: uuid.UUID) -> None: ...
    async def record_onboarding(self, run: OnboardingRun) -> None: ...
    async def set_hosted_notes(self, user_id: uuid.UUID, on: bool) -> None: ...
    async def link_oauth(self, guest_id: uuid.UUID, provider: str, sub: str) -> tuple[User, bool]:
        """FR-ONB-3: a new identity upgrades the guest in place (nothing moves); a known one
        gets all the guest's data and the guest is deleted. Returns (user, merged)."""
        ...

    async def ping(self) -> bool: ...


@dataclass
class InMemoryUserRepository:
    users: dict[uuid.UUID, User] = field(default_factory=dict)
    runs: list[OnboardingRun] = field(default_factory=list)
    identities: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)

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

    async def link_oauth(self, guest_id: uuid.UUID, provider: str, sub: str) -> tuple[User, bool]:
        guest = self.users.get(guest_id)
        if guest is None or guest.kind != "guest":
            raise LookupError("not a guest")
        account_id = self.identities.get((provider, sub))
        if account_id is None:
            guest.kind = "oauth"
            self.identities[(provider, sub)] = guest.id
            return guest, False
        account = self.users[account_id]
        account.onboarding_completed_at, account.hosted_notes_opt_in = merged_flags(account, guest)
        for run in self.runs:
            if run.user_id == guest_id:
                run.user_id = account_id
        del self.users[guest_id]
        return account, True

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
        return _user(row)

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

    async def link_oauth(self, guest_id: uuid.UUID, provider: str, sub: str) -> tuple[User, bool]:
        async with self._sessions.begin() as s:  # one transaction: all of it or none of it
            guest = await s.get(UserRow, guest_id, with_for_update=True)
            if guest is None or guest.kind != "guest":
                raise LookupError("not a guest")
            account = await s.scalar(
                select(UserRow)
                .where(UserRow.oauth_provider == provider, UserRow.oauth_sub == sub)
                .with_for_update()
            )
            if account is None:
                guest.kind, guest.oauth_provider, guest.oauth_sub = "oauth", provider, sub
                return _user(guest), False
            ids = {"guest": guest.id, "account": account.id}
            await s.execute(text(_DEDUPE_HOBBIES), ids)
            await s.execute(text(_PLACE_HOBBIES), {**ids, "cap": MERGE_HOBBY_CAP})
            for table, column in (await s.execute(text(_USER_REFS))).all():
                col = _ident(column)
                await s.execute(
                    text(f"UPDATE {_ident(table)} SET {col} = :account WHERE {col} = :guest"),  # noqa: S608 - identifiers from the catalog, quoted
                    ids,
                )
            account.onboarding_completed_at, account.hosted_notes_opt_in = merged_flags(
                _user(account), _user(guest)
            )
            account.last_seen_at = datetime.now(UTC)
            await s.delete(guest)
            return _user(account), True

    async def ping(self) -> bool:
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    async def dispose(self) -> None:
        await self._engine.dispose()


def _user(row: UserRow) -> User:
    kind: UserKind = "oauth" if row.kind == "oauth" else "guest"
    return User(
        id=row.id,
        kind=kind,
        onboarding_completed_at=row.onboarding_completed_at,
        hosted_notes_opt_in=row.hosted_notes_opt_in,
    )
