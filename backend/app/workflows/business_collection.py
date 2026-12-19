"""Bounded collection graph with a durable source/extraction boundary."""

import asyncio
import json
import logging
from asyncio import timeout
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TypedDict
from uuid import UUID

import httpx
from langgraph.graph import END, START, StateGraph
from psycopg import AsyncConnection

from app.agents.collection_planner import CollectionPlanner, Decision
from app.business.coverage import coverage
from app.business.evidence import suspicious
from app.business.extractor import Extraction, extract
from app.business.locations import bind
from app.business.merge import conflicts
from app.business.models import Source
from app.business.reader import Reader, priority
from app.business.rules import scan
from app.business.sections import PagePlan, Section, input_bytes, plan_sections
from app.llm.base import LLMError, LLMOutputError, LLMTransientError
from app.llm.context import call_context
from app.observability.client import ObservedClient
from app.storage.business_jobs import Job, claim, finish, load_source, restore, save

logger = logging.getLogger(__name__)
MAX_CALLS = 50
MAX_PAGES = 25


def safe_label(text: str) -> str:
    return "" if suspicious(text) else text


def location_link(url: str, label: str) -> bool:
    hint = (url + " " + safe_label(label)).casefold()
    return "find-us" in hint or "find us" in hint or branch_link(url, label)


def branch_link(url: str, label: str) -> bool:
    return any(
        word in (url + " " + safe_label(label)).casefold()
        for word in ("locations", "branches", "our stores")
    )


def stop_reason(job: Job) -> str | None:
    state = job.state
    if state.stop:
        return state.stop
    if job.pages_read >= MAX_PAGES:
        return "page_limit"
    if job.model_calls >= MAX_CALLS:
        return "call_limit"
    if state.stagnant >= 3 and not any(
        location_link(u, state.labels.get(u, "")) for u in state.pending or []
    ):
        return "no_progress"
    if state.pending == []:
        return "complete"
    return None


def choose(decision: Decision, urls: list[httpx.URL], has_conflict: bool) -> str | None:
    if decision.action == "finish":
        return None
    if decision.action == "investigate_conflict" and not has_conflict:
        raise ValueError
    index = decision.page_id
    if index is None or not 1 <= index <= len(urls):
        raise ValueError
    return str(urls[index - 1])


class Flow(TypedDict):
    phase: str


class Collection:
    def __init__(self, conn: AsyncConnection, job: Job, client: ObservedClient, reader: Reader):
        self.conn = conn
        self.job = job
        self.client = client
        self.reader = reader
        state = job.state
        if state.pending is not None:
            reader.pending = {httpx.URL(url): None for url in state.pending}
            reader.seen = {httpx.URL(url) for url in state.seen}
            reader.labels = state.labels.copy()
            reader.remaining = MAX_PAGES - job.pages_read

    async def reserve(self) -> None:
        # Reserve before dispatch so an interrupted request cannot refund its budget.
        self.job.state.in_flight = "extract" if self.job.state.processing else "planner"
        self.job.model_calls += 1
        await save(self.conn, self.job)

    async def plan(self) -> str | None:
        job = self.job
        state = job.state
        urls = sorted(
            self.reader.pending,
            key=lambda u: (
                not location_link(str(u), self.reader.labels.get(str(u), "")),
                priority(u),
            ),
        )[:50]
        if location_link(str(urls[0]), self.reader.labels.get(str(urls[0]), "")):
            return str(urls[0])
        if not job.pages_read or job.mode == "deterministic" or state.fallback:
            return str(urls[0])
        eligible = state.locations.eligible(planning=True)
        disputes = conflicts(eligible)
        prompt = json.dumps(
            dict(
                business_type=job.business_type,
                pages_read=job.pages_read,
                validated_facts=len(eligible),
                coverage=coverage(job.business_type, eligible).model_dump(),
                disagreements=[options[0].name for options in disputes.values()],
                available_pages=[
                    dict(
                        id=i,
                        path=safe_label(url.path[:160]),
                        title=safe_label(self.reader.labels.get(str(url), "")),
                    )
                    for i, url in enumerate(urls, 1)
                ],
            )
        )
        for _ in range(2):
            if job.model_calls >= MAX_CALLS - 1:
                break
            await self.reserve()
            try:
                decision = (await CollectionPlanner(self.client).run(state=prompt)).content
                choice = choose(decision, urls, bool(disputes))
                if not choice and state.locations.multiple and not eligible:
                    return str(urls[0])
                return choice
            except (LLMTransientError, TimeoutError):
                break
            except (LLMError, ValueError):
                continue
            finally:
                state.in_flight = None
        state.fallback = True
        state.warnings.append("Using fixed page priorities.")
        return str(urls[0])

    async def route(self, state: Flow) -> Flow:
        job = self.job
        checkpoint = job.state
        if checkpoint.in_flight:
            if checkpoint.in_flight == "planner":
                checkpoint.fallback = True
                checkpoint.warnings.append("Using fixed page priorities.")
            else:
                checkpoint.skipped["interrupted"] += 1
                if checkpoint.page_plan:
                    checkpoint.page_plan.outcomes.append("interrupted")
                else:
                    # A reservation made by an earlier, whole-page worker.
                    checkpoint.processing = None
            checkpoint.in_flight = None
            await save(self.conn, job)
        if checkpoint.processing and (checkpoint.page_plan or job.model_calls < MAX_CALLS):
            return {"phase": "extract"}
        checkpoint.stop = stop_reason(job)
        if checkpoint.stop:
            return {"phase": "done"}
        if not checkpoint.paste_id and not checkpoint.selected:
            checkpoint.selected = await self.plan()
            if not checkpoint.selected:
                checkpoint.stop = "planner_finished"
                return {"phase": "done"}
            await save(self.conn, job)
        return {"phase": "read"}

    async def read(self, state: Flow) -> Flow:
        job = self.job
        checkpoint = job.state
        source = None
        if checkpoint.paste_id:
            checkpoint.processing = checkpoint.paste_id
            checkpoint.pending = []
        else:
            assert checkpoint.selected
            previous = set(self.reader.pending)
            source = await self.reader.read_page(httpx.URL(checkpoint.selected))
            checkpoint.new_links = any(
                priority(link) < 5 for link in self.reader.pending.keys() - previous
            )
            checkpoint.processing = UUID(source.doc_id)
            checkpoint.selected = None
            checkpoint.pending = list(map(str, self.reader.pending))
            checkpoint.labels = self.reader.labels.copy()
            checkpoint.seen = list(map(str, self.reader.seen))
        if source:
            checkpoint.locations.discover(source)
            if any(branch_link(u, checkpoint.labels.get(u, "")) for u in checkpoint.pending or []):
                checkpoint.locations.multiple = True
            checkpoint.facts = checkpoint.locations.eligible()
        job.pages_read += 1
        await save(self.conn, job, source)
        return {"phase": "extract"}

    async def extract_section(self, source: Source, section: Section) -> Extraction:
        return await extract(source, self.client, section=section)

    def record(self, source: Source, result: Extraction, origin: str) -> None:
        checkpoint = self.job.state
        checkpoint.rejected.update(result.rejected)
        checkpoint.rejected_groups.update(result.rejected_groups)
        for fact in result.facts:
            bound = bind(source, fact)
            if not bound:
                checkpoint.rejected["unsupported_location"] += 1
            for entry in bound:
                if entry not in checkpoint.locations.provisional:
                    checkpoint.locations.provisional.append(entry)
        checkpoint.facts = checkpoint.locations.eligible()

    async def process_page(self, source: Source, plan: PagePlan) -> None:
        job = self.job
        checkpoint = job.state
        if not plan.rules_done:
            self.record(source, scan(source, plan), "rules")
            plan.rules_done = True
        for section in plan.sections[len(plan.outcomes) :]:
            if job.model_calls >= MAX_CALLS:
                remaining = len(plan.sections) - len(plan.outcomes)
                checkpoint.skipped["call_limit"] += remaining
                plan.outcomes.extend(["call_limit"] * remaining)
                break
            # The same transaction stores the plan and reserves the next ordinal.
            await self.reserve()
            try:
                result = await self.extract_section(source, section)
            except TimeoutError:
                reason = "timeout"
            except LLMOutputError:
                reason = "invalid_response"
            except LLMTransientError as exc:
                reason = (
                    "timeout"
                    if isinstance(exc.__cause__, (TimeoutError, httpx.TimeoutException))
                    else "unavailable"
                )
            else:
                reason = "ok"
                if "ok" not in plan.outcomes:
                    checkpoint.readable += 1
                checkpoint.sections_done += 1
                self.record(source, result, "model")
            if reason != "ok":
                checkpoint.skipped[reason] += 1
            checkpoint.in_flight = None
            plan.outcomes.append(reason)
            await save(self.conn, job)

    async def evaluate(self, state: Flow) -> Flow:
        job = self.job
        checkpoint = job.state
        assert checkpoint.processing
        source = await load_source(self.conn, job, checkpoint.processing)
        plan = checkpoint.page_plan
        if plan is None:
            plan = plan_sections(source, input_bytes(self.client))
            if checkpoint.paste_id or checkpoint.schema_version < 4:
                checkpoint.locations.discover(source)
                checkpoint.facts = checkpoint.locations.eligible()
            plan.before = len(checkpoint.facts)
            checkpoint.page_plan = plan
            checkpoint.schema_version = 4
            checkpoint.warnings.extend(source.warnings)
            if plan.blocked:
                checkpoint.warnings.append("Skipped possible instructions for AI.")
            if plan.oversized:
                checkpoint.skipped["oversized"] += plan.oversized
            if plan.omitted:
                checkpoint.omitted_lines += plan.omitted
                checkpoint.skipped["section_limit"] += 1
            if source.read_status != "ok":
                checkpoint.skipped["unreadable"] += 1
            elif not plan.sections and not plan.oversized:
                checkpoint.skipped["blocked"] += 1
        elif plan.fingerprint != source.fingerprint:
            raise ValueError("Saved section plan does not match source")
        await self.process_page(source, plan)
        if checkpoint.new_links or len(checkpoint.facts) > plan.before:
            checkpoint.stagnant = 0
        elif "ok" in plan.outcomes:
            checkpoint.stagnant += 1
        checkpoint.section_results[source.doc_id] = plan.outcomes
        checkpoint.processing = None
        checkpoint.page_plan = None
        await save(self.conn, job)
        return {"phase": "route"}

    async def run(self) -> None:
        graph = StateGraph(Flow)
        graph.add_node("route", self.route)
        graph.add_node("read", self.read)
        graph.add_node("extract", self.evaluate)
        graph.add_edge(START, "route")
        graph.add_conditional_edges(
            "route",
            lambda state: state["phase"],
            {"read": "read", "extract": "extract", "done": END},
        )
        graph.add_edge("read", "extract")
        graph.add_edge("extract", "route")
        await graph.compile().ainvoke({"phase": "route"}, config={"recursion_limit": 100})


async def collect(graph: Collection) -> str | None:
    """Use the same deadline, durable recovery and publication in replay and live jobs."""
    job = graph.job
    error = None
    if job.state.schema_version < 4 and (job.pages_read or job.state.start_revision is None):
        return await finish(graph.conn, job, "business_changed")
    deadline = timeout(max(0, job.remaining_seconds()))
    try:
        async with deadline:
            await graph.run()
    except TimeoutError:
        if not deadline.expired():
            raise
        await restore(graph.conn, job)
        job.state.stop = "time_limit"
        if plan := job.state.page_plan:
            unfinished = len(plan.sections) - len(plan.outcomes)
            if unfinished:
                job.state.skipped["timeout"] += unfinished
                plan.outcomes.extend(["timeout"] * unfinished)
        elif job.state.processing or job.state.selected:
            job.state.skipped["timeout"] += 1
        job.state.in_flight = None
    except LLMError:
        error = "extraction_failed"
    return await finish(graph.conn, job, error)


async def run_next(url: str, client: ObservedClient) -> bool:
    async with await AsyncConnection.connect(url, autocommit=True, connect_timeout=5) as conn:
        job = await claim(conn)
        if not job:
            return False
        try:
            with call_context(
                source="business", business_id=job.business_id, business_job_id=job.id
            ):
                async with Reader(job.website) as reader:
                    await collect(Collection(conn, job, client, reader))
        except Exception:
            logger.exception("Business collection failed for job %s", job.id)
            await finish(conn, job, "collection_failed")
        return True


@asynccontextmanager
async def business_worker(url: str, client: ObservedClient) -> AsyncIterator[None]:
    async def serve() -> None:
        while True:
            try:
                if await run_next(url, client):
                    continue
            except Exception:
                logger.exception("Could not process business job")
            await asyncio.sleep(2)

    task = asyncio.create_task(serve())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
