"""Session advisory locks release on disconnect. No transaction spans network I/O."""

from collections import Counter
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app.business.locations import Locations
from app.business.models import Fact, Source
from app.business.sections import PagePlan
from app.storage.business_facts import Missing, Sheet, rows, source_row


class Checkpoint(BaseModel):
    schema_version: Literal[1, 2, 3, 4] = 1
    locations: Locations = Field(default_factory=Locations)
    page_plan: PagePlan | None = None
    section_results: dict[str, list[str]] = Field(default_factory=dict)
    sections_done: int = 0
    omitted_lines: int = 0
    start_revision: int | None = None
    in_flight: Literal["planner", "extract"] | None = None
    skipped: Counter[str] = Field(default_factory=Counter)
    complete: bool | None = None
    paste_id: UUID | None = None
    processing: UUID | None = None
    pending: list[str] | None = None
    seen: list[str] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)
    selected: str | None = None
    facts: list[Fact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    rejected_groups: Counter[str] = Field(default_factory=Counter)
    rejected: Counter[str] = Field(default_factory=Counter)
    stagnant: int = 0
    fallback: bool = False
    new_links: bool = False
    readable: int = 0
    stop: str | None = None


class Job(BaseModel):
    id: UUID
    business_id: UUID
    editor_id: UUID | None
    business_type: str
    website: str
    started_at: datetime
    mode: str
    pages_read: int
    model_calls: int
    state: Checkpoint

    def remaining_seconds(self) -> float:
        return 900 - (datetime.now(UTC) - self.started_at).total_seconds()


async def claim(conn: AsyncConnection) -> Job | None:
    cursor = await conn.execute("""SELECT id FROM business_read_jobs
        WHERE status IN ('queued','running') ORDER BY created_at""")
    for (jid,) in await cursor.fetchall():
        result = await conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s::text,19))", (jid,)
        )
        if await result.fetchone() != (True,):
            continue
        jobs = await rows(
            conn,
            """
            UPDATE business_read_jobs j SET status='running',started_at=coalesce(started_at,now()),
                state=CASE WHEN j.status='queued' AND NOT (j.state ? 'start_revision')
                    THEN j.state||jsonb_build_object('start_revision',b.revision,'schema_version',4)
                    ELSE j.state END
            FROM businesses b WHERE j.id=%s AND j.business_id=b.id
                AND j.status IN ('queued','running')
            RETURNING to_jsonb(j)||jsonb_build_object('editor_id',b.editor_id,
                'business_type',b.business_type,'website',b.website)
        """,
            jid,
        )
        if jobs:
            return Job.model_validate(jobs[0])
    return None


async def save(conn: AsyncConnection, job: Job, source: Source | None = None) -> None:
    state = job.state
    async with conn.transaction():
        if source:
            await source_row(conn, job.business_id, source, job.id)
        result = await conn.execute(
            """UPDATE business_read_jobs SET state=%s,pages_read=%s,
            pages_discovered=%s,facts_found=%s,model_calls=%s
            WHERE id=%s AND business_id=%s AND status='running'""",
            (
                Jsonb(state.model_dump(mode="json")),
                job.pages_read,
                job.pages_read + len(state.pending or []),
                len(state.facts),
                job.model_calls,
                job.id,
                job.business_id,
            ),
        )
        if not result.rowcount:
            raise Missing


async def load_source(conn: AsyncConnection, job: Job, sid: UUID) -> Source:
    result = await rows(
        conn,
        """SELECT to_jsonb(s)||jsonb_build_object('doc_id',s.id)
        FROM business_sources s WHERE business_id=%s AND job_id=%s AND id=%s""",
        job.business_id,
        job.id,
        sid,
    )
    if not result:
        raise Missing
    return Source.model_validate(result[0])


async def restore(conn: AsyncConnection, job: Job) -> None:
    """Discard work interrupted between an in-memory change and its durable save."""
    saved = await rows(
        conn,
        """SELECT to_jsonb(j) FROM business_read_jobs j
        WHERE id=%s AND business_id=%s AND status='running'""",
        job.id,
        job.business_id,
    )
    if not saved:
        raise Missing
    job.state = Checkpoint.model_validate(saved[0]["state"])
    job.pages_read = saved[0]["pages_read"]
    job.model_calls = saved[0]["model_calls"]


def outcome(job: Job, error: str | None = None) -> str | None:
    state = job.state
    limited = state.stop == "time_limit" or (
        state.stop in ("call_limit", "page_limit")
        and bool(state.pending or state.processing or state.selected)
    )
    if not error and not state.readable and not state.facts:
        error = (
            state.stop
            if limited
            else ("extraction_failed" if job.model_calls else "no_readable_pages")
        )
    state.complete = not (error or limited or state.skipped)
    return error


async def finish(conn: AsyncConnection, job: Job, error: str | None = None) -> str | None:
    async with conn.transaction():
        sheet = Sheet(conn, job.business_id, job.editor_id)
        await sheet.load()
        current = await sheet.one(
            """SELECT to_jsonb(j) FROM business_read_jobs j
            WHERE business_id=%s AND id=%s FOR UPDATE""",
            job.id,
        )
        if current["status"] != "running":
            return current["stop_reason"] if current["status"] == "failed" else None
        scope = job.state.locations
        if not error and (
            sheet.revision != job.state.start_revision
            or scope.revision != sheet.business["location_revision"]
        ):
            error = "business_changed"
        if job.state.schema_version < 4 and job.state.facts:
            error = "business_changed"
        if scope.provisional:
            job.state.facts = scope.eligible()
        if scope.multiple and (
            not scope.target
            or scope.counts["uncertain"]
            or not any(scope.target.matches(c.key) for c in scope.choices)
        ):
            job.state.skipped["location_unresolved"] += 1
        error = outcome(job, error)
        if not error:
            await sheet.record_locations(scope, not job.state.complete or bool(job.state.paste_id))
            job.state.missing = await sheet.publish(
                job.id, job.state.facts, bool(job.state.paste_id), partial=not job.state.complete
            )
            if job.state.missing:
                job.state.warnings.append("Some confirmed facts were missing on this read.")
        await save(conn, job)
        await conn.execute(
            """UPDATE business_read_jobs SET status=%s,stop_reason=%s,
            finished_at=now() WHERE id=%s AND business_id=%s AND status='running'""",
            ("failed" if error else "completed", error or job.state.stop, job.id, job.business_id),
        )
        return error
