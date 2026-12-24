"""Batch numeric call and stage measurements into Postgres."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal, LiteralString, cast

from psycopg import AsyncConnection, Error, sql

from app.llm.base import ModelTier, Usage
from app.llm.context import CallContext, call_context, llm_call_context

logger = logging.getLogger(__name__)
_SCHEMA_PATH = Path(__file__).with_name("observability_schema.sql")
_SCHEMA_LOCK = 46993
_BATCH_SIZE = 100
_QUEUE_SIZE = 4096
type TimedStep = Literal["retrieval", "reranking"]


@dataclass(frozen=True)
class CallRecord:
    context: CallContext
    provider: str
    model: str
    tier: ModelTier
    usage: Usage | None
    latency_ms: float
    error_kind: str | None
    created_at: datetime
    cache_hit: bool = False


@dataclass(frozen=True)
class StepRecord:
    context: CallContext
    step: TimedStep
    latency_ms: float
    created_at: datetime
    cache_hit: bool | None = None


type LedgerRecord = CallRecord | StepRecord
_timing_ledger: ContextVar[Ledger | None] = ContextVar("timing_ledger", default=None)


@contextmanager
def capture_timings(ledger: Ledger | None) -> Iterator[None]:
    token = _timing_ledger.set(ledger)
    try:
        yield
    finally:
        _timing_ledger.reset(token)


@contextmanager
def measure_step(step: TimedStep) -> Iterator[None]:
    ledger = _timing_ledger.get()
    if ledger is None:
        yield
        return
    started = perf_counter()
    try:
        yield
    finally:
        ledger.record(
            StepRecord(
                llm_call_context.get(), step, (perf_counter() - started) * 1000, datetime.now(UTC)
            )
        )


def record_cache_lookup(*, hit: bool, latency_ms: float) -> None:
    ledger = _timing_ledger.get()
    if ledger is not None:
        ledger.record(
            StepRecord(llm_call_context.get(), "retrieval", latency_ms, datetime.now(UTC), hit)
        )


def record_cached_usage(
    usage: Usage, *, provider: str, agent: str, tier: ModelTier, latency_ms: float = 0
) -> None:
    ledger = _timing_ledger.get()
    if ledger is not None:
        with call_context(agent=agent):
            ledger.record(
                CallRecord(
                    llm_call_context.get(),
                    provider,
                    usage.model,
                    tier,
                    usage.model_copy(update={"cost_usd": 0.0}),
                    latency_ms,
                    None,
                    datetime.now(UTC),
                    cache_hit=True,
                )
            )


class Ledger:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        self._queue: asyncio.Queue[LedgerRecord | None] = asyncio.Queue(maxsize=_QUEUE_SIZE)
        self._dropped = 0

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK,))
            schema = cast(LiteralString, _SCHEMA_PATH.read_text(encoding="utf-8"))
            await conn.execute(sql.SQL(schema))
        writer = asyncio.create_task(self._write_batches())
        try:
            yield
        finally:
            await self._queue.put(None)
            await writer

    def record(self, record: LedgerRecord) -> None:
        if record.context.source is None:
            return
        try:
            self._queue.put_nowait(record)
        except asyncio.QueueFull:
            self._dropped += 1

    async def _write_batches(self) -> None:
        while True:
            first = await self._queue.get()
            if first is None:
                return
            batch = [first]
            # Give nearby calls time to join the same database transaction.
            await asyncio.sleep(0.05)
            stopping = False
            while len(batch) < _BATCH_SIZE and not self._queue.empty():
                record = self._queue.get_nowait()
                if record is None:
                    stopping = True
                    break
                batch.append(record)
            if self._dropped:
                logger.warning("Ledger queue full; dropped %d measurements", self._dropped)
                self._dropped = 0
            try:
                await self._write_batch(batch)
            except (Error, OSError) as exc:
                logger.warning(
                    "Ledger could not write %d measurements: %s", len(batch), type(exc).__name__
                )
            if stopping:
                return

    async def _write_batch(self, batch: list[LedgerRecord]) -> None:
        calls, timings = [], []
        for record in batch:
            context = record.context
            attribution = (
                context.review_id,
                context.version,
                context.source,
                context.agent or "unattributed",
            )
            if isinstance(record, CallRecord):
                usage = record.usage
                calls.append(
                    (
                        *attribution,
                        record.provider,
                        record.model,
                        record.tier,
                        usage.input_tokens if usage else None,
                        usage.output_tokens if usage else None,
                        record.latency_ms,
                        usage.cost_usd if usage else None,
                        record.error_kind is None,
                        record.error_kind,
                        record.created_at,
                        record.cache_hit,
                        context.business_id,
                        context.business_job_id,
                    )
                )
            else:
                timings.append(
                    (
                        *attribution,
                        record.step,
                        record.latency_ms,
                        record.created_at,
                        record.cache_hit,
                    )
                )
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor() as cursor,
        ):
            await cursor.execute("SET LOCAL statement_timeout = '5s'")
            if calls:
                await cursor.executemany(
                    """
                    INSERT INTO llm_calls (
                        review_id, version, source, agent, provider, model, tier, input_tokens,
                        output_tokens, latency_ms, cost_usd, ok, error_kind, created_at, cache_hit,
                        business_id,business_job_id
                    ) VALUES (%s,%s,%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    calls,
                )
            if timings:
                await cursor.executemany(
                    """
                    INSERT INTO step_timings (
                        review_id, version, source, agent, step, latency_ms, created_at, cache_hit
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    timings,
                )
