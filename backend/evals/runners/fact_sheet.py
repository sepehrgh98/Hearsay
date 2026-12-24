"""Replay frozen graphs using the production collection workflow and local Ollama."""

import argparse
import asyncio
import hashlib
import json
import os
from time import perf_counter
from typing import Any
from uuid import uuid4

import httpx
from langsmith import tracing_context
from psycopg import AsyncConnection, sql
from psycopg.conninfo import make_conninfo

from app.business.models import Source
from app.business.reader import Reader
from app.core.config import Settings
from app.llm.base import LLMError
from app.llm.context import call_context
from app.llm.ollama import OllamaClient
from app.observability.client import ObservedClient
from app.observability.ledger import Ledger
from app.storage.business_jobs import claim
from app.storage.reviews import ReviewRepository
from app.workflows.business_collection import Collection, Flow
from evals.benchmarks.fact_sheet.snapshot import DATA, RESULTS, SITES, SNAP, snapshot

MODEL = "qwen3:8b"


class Replay(Reader):
    """No network fallback. Keep only links within the frozen graph."""

    def __init__(self, start: str, pages: dict[str, Any]):
        super().__init__(start)
        self.pages = pages
        self.read: list[str] = []
        self.discovered = {start}
        self.censored: set[str] = set()

    async def read_page(self, url: httpx.URL) -> Source:
        del self.pending[url]
        self.read.append(str(url))
        self.remaining -= 1
        row = self.pages[str(url)]
        source = Source.model_validate(row["source"])
        if source.fingerprint != row["fingerprint"]:
            raise ValueError("Snapshot fingerprint mismatch")
        self.seen.add(url)
        if source.address:
            target = httpx.URL(source.address)
            self.seen.add(target)
            self.pending.pop(target, None)
        for address, label in row["links"].items():
            if address not in self.pages:
                self.censored.add(address)
                continue
            self.discovered.add(address)
            link = httpx.URL(address)
            self.labels[address] = label
            if link not in self.seen:
                self.pending[link] = None
        return source


class TimedCollection(Collection):
    first: float | None = None
    started: float
    invalid_decisions: int = 0

    async def plan(self) -> str | None:
        before = self.job.model_calls
        result = await super().plan()
        calls = self.job.model_calls - before
        self.invalid_decisions += max(0, calls - int(not self.job.state.fallback))
        return result

    async def evaluate(self, state: Flow) -> Flow:
        result = await super().evaluate(state)
        if self.first is None and self.job.state.facts:
            self.first = perf_counter() - self.started
        return result


async def run_case(key: str, mode: str, url: str, refresh: bool) -> None:
    kind, start = SITES[key]
    raw = (SNAP / f"{key}.json").read_bytes()
    gold = (DATA / "gold" / f"{key}.json").read_bytes()
    digest = hashlib.sha256(raw + gold + MODEL.encode()).hexdigest()
    target = RESULTS / f"{key}-{mode}.json"
    if target.exists() and not refresh:
        if json.loads(target.read_text())["digest"] != digest:
            raise ValueError("Inputs changed. Use --refresh.")
        return
    print("start", key, mode, flush=True)
    config = Settings.model_construct(
        llm_provider="ollama",
        ollama_host="http://127.0.0.1:11434",
        ollama_fast_model=MODEL,
        ollama_temperature=0,
        ollama_seed=11,
        demo_mode=False,
    )
    await ReviewRepository(url).initialize()
    ledger = Ledger(url)
    client = ObservedClient(OllamaClient(config), ledger, config)
    bid = uuid4()
    reader = Replay(start, json.loads(raw))
    async with await AsyncConnection.connect(url, autocommit=True) as conn, reader:
        await conn.execute(
            """INSERT INTO businesses(id,name,website,business_type,city)
            VALUES (%s,%s,%s,%s,'Toronto')""",
            (bid, key, start, kind),
        )
        await conn.execute(
            "INSERT INTO business_read_jobs(business_id,mode) VALUES (%s,%s)", (bid, mode)
        )
        job = await claim(conn)
        assert job and job.business_id == bid
        graph = TimedCollection(conn, job, client, reader)
        error = None
        async with ledger.run():
            graph.started = perf_counter()
            with (
                call_context(source="eval", business_id=bid, business_job_id=job.id),
                tracing_context(enabled=False),
            ):
                try:
                    async with asyncio.timeout(job.remaining_seconds()):
                        await graph.run()
                except TimeoutError:
                    error = "timeout"
                except LLMError as exc:
                    error = type(exc).__name__
                elapsed = perf_counter() - graph.started
        cursor = await conn.execute(
            """SELECT agent,input_tokens,output_tokens,latency_ms,cost_usd,ok
            FROM llm_calls WHERE business_job_id=%s ORDER BY id""",
            (job.id,),
        )
        calls = await cursor.fetchall()
        if not error and len(calls) != job.model_calls:
            raise RuntimeError("Incomplete call ledger")
        report = dict(
            key=key,
            mode=mode,
            digest=digest,
            model=MODEL,
            seed=11,
            seconds=elapsed,
            first=graph.first,
            invalid_decisions=graph.invalid_decisions,
            read=reader.read,
            discovered=sorted(reader.discovered),
            censored=len(reader.censored),
            calls=calls,
            error=error,
            state=job.state.model_dump(mode="json", exclude={"labels", "pending", "seen"}),
        )
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, default=str))
        tmp.replace(target)
        print(
            "done",
            key,
            mode,
            round(elapsed),
            len(calls),
            len(job.state.facts),
            job.state.stop,
            error,
        )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode", choices=["snapshot", "agentic", "deterministic", "compare", "review"]
    )
    parser.add_argument("--business", choices=list(SITES))
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    keys = [args.business] if args.business else list(SITES)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if args.mode == "snapshot":
        await snapshot(keys)
        return
    if args.mode == "review":
        from evals.benchmarks.fact_sheet.review import reference_review

        reference_review(keys)
        return
    if args.mode == "compare":
        from evals.benchmarks.fact_sheet.score import compare

        compare(keys)
        return
    db = os.environ["FACT_SHEET_DATABASE_URL"]
    async with await AsyncConnection.connect(db, autocommit=True) as conn:
        for key in keys:
            schema = sql.Identifier("fact_eval_" + uuid4().hex)
            await conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
            try:
                await run_case(
                    key,
                    args.mode,
                    make_conninfo(db, options=f"-csearch_path={schema.as_string(None)}"),
                    args.refresh,
                )
            finally:
                await conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


if __name__ == "__main__":
    asyncio.run(main())
