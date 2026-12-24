"""Postgres storage for durable review jobs and draft versions."""

from collections.abc import AsyncIterator, Callable, Collection, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal, LiteralString, cast
from uuid import UUID, uuid4

from psycopg import AsyncConnection, sql
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from app.memory.findings import ReviewFinding
from app.models.editor_decision import (
    ApproveDecision,
    EditorDecision,
    RecordedDecision,
    RejectDecision,
    SendBackDecision,
)
from app.models.fact_check import ClaimResult
from app.models.progress import ReviewProgress
from app.security.audit import AuditRepository, append_event
from app.security.workspaces import (
    NoMemoryOwner,
    memory_owner,
    restricted,
    workspace_id,
    workspace_scope,
)
from app.storage.memory import MemoryStore, append_precedents, append_signal, backfill_habits

_SCHEMA_PATHS = (
    Path(__file__).with_name("review_schema.sql"),
    Path(__file__).with_name("business_schema.sql"),
    Path(__file__).resolve().parents[1] / "connectors" / "connectors_schema.sql",
)
# Serialize schema initialization across app instances on the same database.
_SCHEMA_LOCK = 46991
_MAX_ATTEMPTS = 3

type ReviewStatus = Literal[
    "queued", "running", "waiting_for_editor", "revising", "approved", "rejected", "failed"
]


@dataclass(frozen=True)
class ReviewJob:
    id: UUID
    status: ReviewStatus
    current_version: int
    created_at: datetime
    updated_at: datetime
    last_error: str | None = field(default=None, kw_only=True)
    progress: ReviewProgress | None = field(default=None, kw_only=True)
    is_sample: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class ReviewListItem(ReviewJob):
    preview: str


@dataclass(frozen=True)
class ReviewListHead(ReviewListItem):
    """A list row plus the start of the current draft, unflattened, for deriving a title."""

    head: str
    owner_label: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class ReviewVersion:
    review_id: UUID
    version: int
    text: str
    created_by: Literal["writer", "ai"]
    created_at: datetime


class ReviewRepository:
    def __init__(self, database_url: str, *, demo_mode: bool = False) -> None:
        self._database_url = database_url
        self._demo_mode = demo_mode
        self.audit = AuditRepository(database_url)
        self.memory = MemoryStore(database_url)

    async def initialize(self) -> None:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK,))
            # The schema is checked-in SQL, with no runtime inputs interpolated.
            for path in _SCHEMA_PATHS:
                schema = cast(LiteralString, path.read_text(encoding="utf-8"))
                await conn.execute(sql.SQL(schema))
            await backfill_habits(conn)

    async def create_review(self, text: str) -> ReviewJob:
        if not text.strip():
            raise ValueError("Review text must not be blank.")

        review_id = uuid4()
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(ReviewJob)) as cursor,
        ):
            await cursor.execute(
                """
                INSERT INTO reviews (id, status, current_version, workspace_id)
                VALUES (%s, 'queued', 1, %s)
                RETURNING id, status, current_version, created_at, updated_at
                """,
                (review_id, workspace_id()),
            )
            job = await cursor.fetchone()
            assert job is not None
            await conn.execute(
                """
                INSERT INTO review_versions (review_id, version, text, created_by)
                VALUES (%s, 1, %s, 'writer')
                """,
                (review_id, text),
            )
            await append_event(conn, "review_created", review_id=review_id, version=1)
            await conn.execute("NOTIFY editoralflow_review_jobs")
        return job

    async def get_review(self, review_id: UUID) -> ReviewJob | None:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(ReviewJob)) as cursor,
        ):
            await cursor.execute(
                """
                SELECT id, status, current_version, created_at, updated_at, last_error, progress,
                       is_sample
                FROM reviews WHERE id = %s AND (NOT %s OR workspace_id = %s)
                """,
                (review_id, restricted(), workspace_id()),
            )
            return await cursor.fetchone()

    async def list_versions(self, review_id: UUID) -> list[ReviewVersion]:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(ReviewVersion)) as cursor,
        ):
            await cursor.execute(
                """
                SELECT review_id, version, text, created_by, created_at
                FROM review_versions WHERE review_id = %s ORDER BY version
                """,
                (review_id,),
            )
            return await cursor.fetchall()

    @asynccontextmanager
    async def claim_review(
        self, worker_id: UUID, lease_seconds: float
    ) -> AsyncIterator[ReviewJob | None]:
        async with (
            await AsyncConnection.connect(
                self._database_url, connect_timeout=5, autocommit=True
            ) as conn,
            conn.cursor(row_factory=class_row(ReviewJob)) as jobs,
        ):
            excluded: list[UUID] = []
            job = None
            while True:
                async with conn.transaction():
                    candidate = await conn.execute(
                        """
                        SELECT id, attempts FROM reviews
                        WHERE status IN ('queued', 'running', 'revising')
                          AND (heartbeat_at IS NULL
                               OR heartbeat_at <= now() - make_interval(secs => %s))
                          AND id <> ALL(%s::uuid[])
                        ORDER BY heartbeat_at NULLS FIRST, created_at, id
                        LIMIT 1 FOR UPDATE SKIP LOCKED
                        """,
                        (lease_seconds, excluded),
                    )
                    row = await candidate.fetchone()
                    if row is None:
                        break
                    review_id, attempts = row
                    locked = await conn.execute(
                        "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
                        (str(review_id),),
                    )
                    if await locked.fetchone() != (True,):
                        excluded.append(review_id)
                        continue
                    if attempts >= _MAX_ATTEMPTS:
                        await conn.execute(
                            """
                            UPDATE reviews SET status = 'failed', claimed_by = NULL,
                                heartbeat_at = NULL, updated_at = now(), progress = NULL,
                                last_error = COALESCE(
                                    last_error, 'The review worker stopped repeatedly.'
                                )
                            WHERE id = %s
                            """,
                            (review_id,),
                        )
                        await conn.execute(
                            "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
                            (str(review_id),),
                        )
                        continue
                    await jobs.execute(
                        """
                        UPDATE reviews SET claimed_by = %s, heartbeat_at = now(),
                            status = CASE WHEN status = 'queued' THEN 'running' ELSE status END,
                            attempts = attempts + 1, updated_at = now()
                        WHERE id = %s
                        RETURNING id, status, current_version, created_at, updated_at,
                            last_error, progress
                        """,
                        (worker_id, review_id),
                    )
                    job = await jobs.fetchone()
                break
            yield job

    async def heartbeat(self, review_id: UUID, worker_id: UUID) -> bool:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            result = await conn.execute(
                """
                UPDATE reviews SET heartbeat_at = now()
                WHERE id = %s AND claimed_by = %s
                """,
                (review_id, worker_id),
            )
            return result.rowcount == 1

    async def finish_claim(
        self,
        review_id: UUID,
        worker_id: UUID,
        *,
        status: ReviewStatus | None = None,
        error: str | None = None,
    ) -> None:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            await conn.execute(
                """
                UPDATE reviews SET status = CASE
                        WHEN %s::text IS NOT NULL AND attempts >= %s THEN 'failed'
                        ELSE COALESCE(%s, status)
                    END,
                    claimed_by = NULL, heartbeat_at = NULL, last_error = %s, updated_at = now(),
                    progress = CASE
                        WHEN %s::text IS NOT NULL OR attempts >= %s THEN NULL
                        ELSE progress
                    END
                WHERE id = %s AND claimed_by = %s
                """,
                (error, _MAX_ATTEMPTS, status, error, status, _MAX_ATTEMPTS, review_id, worker_id),
            )

    async def save_progress(
        self, review_id: UUID, worker_id: UUID, version: int, progress: ReviewProgress
    ) -> bool:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            result = await conn.execute(
                """
                UPDATE reviews SET progress = %s, progress_written_at = statement_timestamp()
                WHERE id = %s AND claimed_by = %s AND current_version = %s
                  AND status IN ('running', 'revising')
                  AND (progress_written_at IS NULL
                       OR progress_written_at <= statement_timestamp() - interval '1 second')
                """,
                (Jsonb(progress), review_id, worker_id, version),
            )
            return result.rowcount == 1

    async def listen_for_reviews(self, wake: Callable[[], None]) -> None:
        async with await AsyncConnection.connect(
            self._database_url, connect_timeout=5, autocommit=True
        ) as conn:
            await conn.execute("LISTEN editoralflow_review_jobs")
            wake()
            async for _ in conn.notifies():
                wake()

    async def pending_reviews(self) -> list[UUID]:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            cursor = await conn.execute(
                """
                SELECT id FROM reviews WHERE status IN ('queued', 'running', 'revising')
                ORDER BY created_at, id
                """
            )
            return [review_id for (review_id,) in await cursor.fetchall()]

    @asynccontextmanager
    async def lock_review(self, review_id: UUID) -> AsyncIterator[bool]:
        """Keep two workers from driving the same checkpoint thread concurrently."""
        async with await AsyncConnection.connect(
            self._database_url, connect_timeout=5, autocommit=True
        ) as conn:
            cursor = await conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (str(review_id),)
            )
            row = await cursor.fetchone()
            assert row is not None
            # Closing the session releases its lock, including after cancellation.
            yield bool(row[0])

    async def transition(
        self, review_id: UUID, *, expected: ReviewStatus, status: ReviewStatus
    ) -> bool:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            cursor = await conn.execute(
                """
                UPDATE reviews SET status = %s, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s AND status = %s
                """,
                (status, review_id, expected),
            )
            return cursor.rowcount == 1

    async def list_reviews(self) -> list[ReviewListItem]:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(ReviewListItem)) as cursor,
        ):
            await cursor.execute(
                """
                SELECT r.id, r.status, r.current_version, r.created_at, r.updated_at, r.progress,
                       left(trim(regexp_replace(v.text, '[[:space:]]+', ' ', 'g')), 160) AS preview
                FROM reviews r
                JOIN review_versions v ON v.review_id = r.id AND v.version = r.current_version
                WHERE NOT %s OR r.workspace_id = %s
                ORDER BY r.created_at DESC, r.id DESC
                """,
                (restricted(), workspace_id()),
            )
            return await cursor.fetchall()

    async def list_review_heads(self) -> list[ReviewListHead]:
        """Same rows and order as `list_reviews`, with the draft's first 400 characters."""
        scope = workspace_scope.get()
        include_owner = bool(scope and scope.admin)
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(ReviewListHead)) as cursor,
        ):
            await cursor.execute(
                """
                SELECT r.id, r.status, r.current_version, r.created_at, r.updated_at, r.progress,
                       left(trim(regexp_replace(v.text, '[[:space:]]+', ' ', 'g')), 160) AS preview,
                       left(v.text, 400) AS head,
                       CASE WHEN %s THEN COALESCE(a.email, 'Guest') END AS owner_label
                FROM reviews r
                JOIN review_versions v ON v.review_id = r.id AND v.version = r.current_version
                LEFT JOIN workspaces w ON %s AND w.id = r.workspace_id
                LEFT JOIN editor_accounts a ON a.id = w.editor_account_id
                WHERE NOT %s OR r.workspace_id = %s
                ORDER BY r.created_at DESC, r.id DESC
                """,
                (include_owner, include_owner, restricted(), workspace_id()),
            )
            return await cursor.fetchall()

    async def record_decision(
        self,
        review_id: UUID,
        version: int,
        decision: EditorDecision,
        claims: Collection[ClaimResult] = (),
    ) -> RecordedDecision | None:
        """Atomically record the editor's choice and make the job eligible to resume.

        `claims` are the checked claims, so that an override is remembered with its text.
        """
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(RecordedDecision)) as cursor,
        ):
            updated = await conn.execute(
                """
                UPDATE reviews SET status = %s, updated_at = CURRENT_TIMESTAMP,
                    attempts = 0, claimed_by = NULL, heartbeat_at = NULL, last_error = NULL,
                    progress = NULL
                WHERE id = %s AND current_version = %s AND status = 'waiting_for_editor'
                    AND (NOT %s OR workspace_id = %s)
                """,
                (
                    "revising" if isinstance(decision, SendBackDecision) else "running",
                    review_id,
                    version,
                    restricted(),
                    workspace_id(),
                ),
            )
            if updated.rowcount != 1:
                return None

            notes = None
            if isinstance(decision, RejectDecision):
                notes = decision.reason
            elif isinstance(decision, SendBackDecision):
                notes = decision.notes
            overrides = (
                [item.model_dump(mode="json") for item in decision.overrides]
                if isinstance(decision, ApproveDecision)
                else []
            )
            scope = workspace_scope.get()
            await cursor.execute(
                """
                INSERT INTO editor_decisions
                    (review_id, version, action, editor_name, notes, overrides, editor_account_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, review_id, version, action, editor_name, notes, overrides, created_at
                """,
                (
                    review_id,
                    version,
                    decision.action,
                    decision.editor_name,
                    notes,
                    Jsonb(overrides),
                    scope.editor_id if scope else None,
                ),
            )
            saved = await cursor.fetchone()
            assert saved is not None
            await append_event(
                conn,
                decision.action,
                review_id=review_id,
                version=version,
                details={"decision_id": saved.id},
            )
            if isinstance(decision, ApproveDecision):
                for override in decision.overrides:
                    await append_event(
                        conn,
                        "override_saved",
                        review_id=review_id,
                        version=version,
                        details={"claim_id": override.claim_id, "label": override.label},
                    )
                with suppress(NoMemoryOwner):
                    await append_precedents(
                        conn,
                        decision.overrides,
                        claims,
                        review_id=review_id,
                        version=version,
                        editor=memory_owner(self._demo_mode),
                    )
            await conn.execute("NOTIFY editoralflow_review_jobs")
            return saved

    async def list_decisions(self, review_id: UUID) -> list[RecordedDecision]:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(RecordedDecision)) as cursor,
        ):
            await cursor.execute(
                """
                SELECT id, review_id, version, action, editor_name, notes, overrides, created_at
                FROM editor_decisions WHERE review_id = %s ORDER BY id
                """,
                (review_id,),
            )
            return await cursor.fetchall()

    async def group_findings(
        self, review_id: UUID, version: int, findings: Collection[ReviewFinding]
    ) -> frozenset[str]:
        return await self.memory.group(review_id, version, findings, demo_mode=self._demo_mode)

    async def set_aside_findings(self, review_id: UUID, version: int) -> frozenset[str]:
        return await self.memory.set_aside(review_id, version)

    async def grouped_refs(self) -> dict[UUID, frozenset[str]]:
        """What the current editor's habits grouped, by review. Nobody else sees it."""
        try:
            return await self.memory.grouped_refs(memory_owner(self._demo_mode))
        except NoMemoryOwner:
            return {}

    async def save_revision(
        self,
        review_id: UUID,
        previous_version: int,
        text: str,
        kept: Sequence[ReviewFinding] = (),
    ) -> None:
        """Persist a new draft once, including when the worker replays this step.

        `kept` findings are saved as signals from the editor who sent the draft back.
        """
        version = previous_version + 1
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            cursor = await conn.execute(
                "SELECT current_version, status FROM reviews WHERE id = %s FOR UPDATE",
                (review_id,),
            )
            job = await cursor.fetchone()
            if job == (version, "running"):
                cursor = await conn.execute(
                    """
                    SELECT text, created_by FROM review_versions
                    WHERE review_id = %s AND version = %s
                    """,
                    (review_id, version),
                )
                if await cursor.fetchone() == (text, "ai"):
                    return
            if job != (previous_version, "revising"):
                raise ValueError("Review cannot save a revision from this version or status.")

            await conn.execute(
                """
                INSERT INTO review_versions (review_id, version, text, created_by)
                VALUES (%s, %s, %s, 'ai')
                """,
                (review_id, version, text),
            )
            await conn.execute(
                """
                UPDATE reviews SET current_version = %s, status = 'running', progress = NULL,
                    updated_at = CURRENT_TIMESTAMP WHERE id = %s
                """,
                (version, review_id),
            )
            cursor = await conn.execute(
                """
                SELECT d.editor_account_id FROM editor_decisions d
                WHERE NOT EXISTS (
                    SELECT 1 FROM memory_settings m
                    WHERE m.editor_account_id IS NOT DISTINCT FROM d.editor_account_id
                      AND (m.paused OR m.changed_at >= d.created_at)
                ) AND review_id = %s AND version = %s AND action = 'send_back'
                ORDER BY id DESC LIMIT 1
                """,
                (review_id, previous_version),
            )
            sender = await cursor.fetchone()
            # In demo mode a decision without an account came from the admin, who has no memory.
            if sender is None or (self._demo_mode and sender[0] is None):
                return
            for finding in kept:
                await append_signal(
                    conn,
                    "kept",
                    finding,
                    review_id=review_id,
                    version=previous_version,
                    editor=sender[0],
                )
