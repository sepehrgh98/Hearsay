"""Session advisory locks release on disconnect. No transaction spans network I/O."""

from collections import Counter
from datetime import UTC, datetime
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app.business.models import Fact, Source
from app.storage.business_facts import Missing, Sheet, rows, source_row


class Checkpoint(BaseModel):
    paste_id: UUID | None = None
    processing: UUID | None = None
    pending: list[str] | None = None
    seen: list[str] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)
    selected: str | None = None
    facts: list[Fact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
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
            UPDATE business_read_jobs j SET status='running',started_at=coalesce(started_at,now())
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


async def finish(conn: AsyncConnection, job: Job, error: str | None = None) -> None:
    async with conn.transaction():
        if not error:
            sheet = Sheet(conn, job.business_id, job.editor_id)
            await sheet.load()
            job.state.missing = await sheet.publish(
                job.id, job.state.facts, bool(job.state.paste_id)
            )
            if job.state.missing:
                job.state.warnings.append("Some confirmed facts were missing on this read.")
        await save(conn, job)
        await conn.execute(
            """UPDATE business_read_jobs SET status=%s,stop_reason=%s,
            finished_at=now() WHERE id=%s AND business_id=%s""",
            ("failed" if error else "completed", error or job.state.stop, job.id, job.business_id),
        )
