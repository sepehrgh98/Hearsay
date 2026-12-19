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

from app.agents.fact_extractor import Proposal
from app.business.evidence import suspicious
from app.business.extractor import Extraction, extract
from app.business.locations import address as parse_address
from app.business.models import Source
from app.business.reader import Reader
from app.business.sections import PagePlan, Section
from app.core.config import Settings
from app.llm.context import call_context
from app.observability.client import ObservedClient
from app.observability.ledger import Ledger
from app.storage.business_jobs import claim
from app.storage.reviews import ReviewRepository
from app.workflows.business_collection import Collection, collect
from evals.benchmarks.fact_sheet.diagnostics import (
    MeasuredOllama,
    Row,
    directory,
    manifest,
    proposal_key,
)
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
        source.number_title()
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
    pages: list[Row]
    measurements: MeasuredOllama

    def record(self, source: Source, result: Extraction, origin: str) -> None:
        super().record(source, result, origin)
        page = self.pages[-1]
        if origin == "rules":
            page["rules"] = dict(
                proposed=result.proposed,
                accepted=result.accepted,
                normalized=len(result.facts),
                rejected=dict(result.rejected),
            )
            for key in ("proposed", "accepted", "normalized"):
                page[key] += page["rules"][key]
        if self.first is None and result.facts:
            self.first = perf_counter() - self.started
        for fact in result.facts:
            for ref in fact.citations:
                key = hashlib.sha256(
                    json.dumps([fact.category, fact.name, ref]).encode()
                ).hexdigest()
                origins = page.setdefault("origins", {}).setdefault(key, [])
                if origin not in origins:
                    origins.append(origin)

    async def process_page(self, source: Source, plan: PagePlan) -> None:
        blocked = [i for i, s in enumerate(source.sentences) if suspicious(s)]
        page: Row = dict(
            source_id=source.doc_id,
            status=source.read_status,
            blocked_ids=blocked,
            blocked=len(blocked),
            submitted=0,
            proposed=0,
            accepted=0,
            normalized=0,
            rejected_keys={},
            sections=[],
            omitted=plan.omitted,
            oversized=plan.oversized,
        )
        self.pages.append(page)
        held = sum(self.job.state.locations.counts[k] for k in ("uncertain", "other"))
        try:
            await super().process_page(source, plan)
        finally:
            counts = self.job.state.locations.counts
            page["withheld"] = counts["uncertain"] + counts["other"] - held
            page["duplicates"] = max(
                0, plan.before + page["normalized"] - len(self.job.state.facts) - page["withheld"]
            )

    async def extract_section(self, source: Source, section: Section) -> Extraction:
        page = self.pages[-1]
        index = len(self.measurements.trace)
        row: Row = dict(
            **section.model_dump(), call_index=index, characters=len(section.render(source))
        )
        page["sections"].append(row)

        def reject(proposal: Proposal, reason: str) -> None:
            page["rejected_keys"][
                proposal_key(
                    proposal.model_dump(),
                    proposal.sentence_ids
                    or [i for pair in proposal.evidence if pair for i in (pair.item, pair.price)],
                )
            ] = reason

        try:
            result = await extract(source, self.client, section=section, on_rejection=reject)
        except (Exception, asyncio.CancelledError) as exc:
            row["error"] = type(exc).__name__
            raise
        finally:
            if len(self.measurements.trace) > index:
                page["submitted"] += section.end - section.fresh
                if failure := self.measurements.trace[index]["error"]:
                    row["error"] = failure
        row.update(
            proposed=result.proposed,
            accepted=result.accepted,
            normalized=len(result.facts),
            rejected=dict(result.rejected),
            rejected_groups=dict(result.rejected_groups),
        )
        for key in ("proposed", "accepted", "normalized"):
            page[key] += row[key]
        if self.first is None and result.facts:
            self.first = perf_counter() - self.started
        return result

    first: float | None = None
    started: float
    invalid_decisions: int = 0

    async def plan(self) -> str | None:
        before = self.job.model_calls
        result = await super().plan()
        calls = self.job.model_calls - before
        self.invalid_decisions += max(0, calls - int(not self.job.state.fallback))
        return result


async def run_case(key: str, mode: str, url: str, run: str, assisted: bool = False) -> None:
    kind, start = SITES[key]
    raw = (SNAP / f"{key}.json").read_bytes()
    gold = (DATA / "gold" / f"{key}.json").read_bytes()
    digest = hashlib.sha256(raw + gold + MODEL.encode()).hexdigest()
    scenario = "owner_assisted" if assisted else "automatic"
    target = directory(run) / f"{key}-{mode}.json"
    if target.exists():
        previous = json.loads(target.read_text())
        if previous["digest"] != digest or previous.get("scenario") != scenario:
            raise ValueError("Inputs changed. Choose a new --run.")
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
    metadata = await manifest(config)
    metadata["scenario"] = scenario
    path = target.parent / "manifest.json"
    if path.exists():
        if json.loads(path.read_text()) != metadata:
            raise ValueError("Run configuration changed. Choose a new --run.")
    else:
        with path.open("x") as output:
            json.dump(metadata, output, indent=2)
    await ReviewRepository(url).initialize()
    ledger = Ledger(url)
    measured = MeasuredOllama(config)
    client = ObservedClient(measured, ledger, config)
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
        if assisted and (label := json.loads(gold)["location"]):
            key_address = parse_address(label)
            if not key_address:
                raise ValueError("Invalid assisted address")
            job.state.locations.target = key_address
            job.state.locations.multiple = True
        graph = TimedCollection(conn, job, client, reader)
        graph.pages = []
        graph.measurements = measured
        async with ledger.run():
            graph.started = perf_counter()
            with (
                call_context(source="eval", business_id=bid, business_job_id=job.id),
                tracing_context(enabled=False),
            ):
                error = await collect(graph)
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
            numbered_titles=True,
            scenario=scenario,
            mode=mode,
            digest=digest,
            snapshot_sha256=hashlib.sha256(raw).hexdigest(),
            gold_sha256=hashlib.sha256(gold).hexdigest(),
            trace=dict(pages=graph.pages, calls=measured.trace),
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
    parser.add_argument(
        "--owner-assisted",
        action="store_true",
        help="Simulate explicit owner selection using the benchmark target for both modes",
    )
    parser.add_argument("--business", choices=list(SITES))
    parser.add_argument("--run", help="Experiment name under results/fact_sheet/runs")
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
    if not args.run:
        parser.error("Specify --run NAME to isolate results from the Phase 11 baseline")
    output = directory(args.run)
    output.mkdir(parents=True, exist_ok=True)
    if args.mode == "compare":
        from evals.benchmarks.fact_sheet.score import compare

        compare(keys, output)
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
                    args.run,
                    args.owner_assisted,
                )
            finally:
                await conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


if __name__ == "__main__":
    asyncio.run(main())
