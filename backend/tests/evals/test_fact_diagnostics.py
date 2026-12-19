import json
from collections import Counter
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import httpx
import pytest
from ollama import ChatResponse

from app.business.fetch import Site
from app.business.html import parse_html
from app.business.sections import plan_sections
from app.business.sentences import paste
from app.core.config import Settings
from app.observability.client import ObservedClient
from app.observability.ledger import Ledger
from app.storage.business_jobs import Checkpoint, outcome
from evals.benchmarks.fact_sheet.diagnostics import (
    MeasuredOllama,
    directory,
    manifest,
    page_miss,
    stages,
)
from evals.runners.fact_sheet import TimedCollection


def test_isolated_paths():
    assert directory("trial-1").parts[-2:] == ("runs", "trial-1")
    for invalid in ("..", "../baseline", "a/b", "/tmp", ""):
        with pytest.raises(ValueError):
            directory(invalid)


def replay(monkeypatch: pytest.MonkeyPatch, responses: list):
    config = Settings.model_construct()
    model = MeasuredOllama(config)
    monkeypatch.setattr(model._sdk, "chat", AsyncMock(side_effect=responses))
    job = Mock()
    job.state = Checkpoint()
    job.model_calls = 0
    graph = TimedCollection(Mock(), job, ObservedClient(model, Mock(spec=Ledger), config), Mock())
    graph.started = 0
    graph.pages = []
    graph.measurements = model
    return graph


def response(content: str) -> ChatResponse:
    return ChatResponse.model_validate(
        dict(message={"role": "assistant", "content": content}, done=True)
    )


async def test_failed_attempt_is_private(monkeypatch):
    graph = replay(monkeypatch, [httpx.ReadTimeout("secret")])
    source = paste("Secret bakery")
    monkeypatch.setattr("app.workflows.business_collection.save", AsyncMock())
    await graph.process_page(source, plan_sections(source, 9000))
    assert graph.measurements.trace[0]["attempts"] == 1
    assert page_miss(graph.pages[0], [0]) == "timeout"
    assert "secret" not in json.dumps([graph.pages, graph.measurements.trace]).lower()


async def test_retry_and_stage_counts(monkeypatch):
    site = Site("https://rosa.invalid/")
    source, _ = parse_html(
        site,
        site.start,
        (Path(__file__).parents[1] / "business/bakery/diagnostics.html").read_bytes(),
    )
    item = dict(category="menu", name="Loaf", value="$8.50", sentence_ids=[0])
    payload = json.dumps(dict(facts=[item, item, dict(item, value="$99")]))
    graph = replay(monkeypatch, [response("invalid"), response(payload), response('{"facts":[]}')])
    graph.job.state.processing = UUID(source.doc_id)
    graph.job.state.rejected = Counter()
    graph.job.state.readable = 0
    graph.job.state.new_links = True
    monkeypatch.setattr(
        "app.workflows.business_collection.load_source", AsyncMock(return_value=source)
    )
    monkeypatch.setattr("app.workflows.business_collection.save", AsyncMock())
    graph.reserve = AsyncMock()
    graph.started = 0
    await graph.evaluate({"phase": "extract"})
    trace = dict(pages=graph.pages, calls=graph.measurements.trace)
    assert trace["calls"][0]["retries"] == 1
    assert "Loaf" not in json.dumps(trace)
    assert ["rules", "model"] in graph.pages[0]["origins"].values()
    assert list(graph.pages[0]["rejected_keys"].values()) == ["unsupported_value"]
    report = dict(
        trace=trace,
        read=["a"],
        discovered=["a", "b"],
        state=dict(facts=graph.job.state.facts),
        error=None,
    )
    assert stages(report) == dict(
        discovered=2,
        selected=1,
        readable=1,
        blocked=1,
        submitted=len(source.sentences) - 1,
        proposed=7,
        accepted=6,
        normalized=6,
        duplicates=3,
        published=3,
        attempts=3,
    )
    assert stages(dict(report, error="timeout"))["published"] == 0
    assert page_miss(graph.pages[0], [0]) == "unknown"
    assert page_miss(graph.pages[0], graph.pages[0]["blocked_ids"]) == "blocked_evidence"


async def test_local_manifest(monkeypatch):
    config = Settings.model_construct(ollama_host="http://127.0.0.1:11434")
    response = httpx.Response(
        200,
        request=httpx.Request("GET", config.ollama_host),
        json={"models": [{"name": "qwen3:8b", "digest": "local"}]},
    )
    monkeypatch.setattr(httpx.AsyncClient, "get", AsyncMock(return_value=response))
    monkeypatch.setattr("subprocess.check_output", Mock(side_effect=["abc123", b""]))
    data = await manifest(config)
    assert data["model_digest"] == "local"
    assert data["revision"] == "abc123"
    assert data["settings"]["ollama_num_ctx"] == 16384
    assert set(data["prompts"]) == {"fact_extractor", "collection_planner"}
    assert all(
        set(prompt["files"]) == {"system.txt", "user.txt"} for prompt in data["prompts"].values()
    )


async def test_replay_recovers_without_credit_for_skipped_pages(monkeypatch):
    graph = replay(monkeypatch, [httpx.ReadTimeout("timeout"), response('{"facts":[]}')])
    graph.started = 0
    source = paste("Rosa's bakery")
    monkeypatch.setattr(
        "app.workflows.business_collection.load_source", AsyncMock(return_value=source)
    )
    monkeypatch.setattr("app.workflows.business_collection.save", AsyncMock())
    graph.job.model_calls = 0
    for step in range(2):
        graph.job.state.processing = UUID(source.doc_id)
        await graph.evaluate({"phase": "extract"})
        assert graph.job.state.processing is None and graph.job.state.in_flight is None
        assert graph.job.state.skipped == {"timeout": 1}
        assert outcome(graph.job) == ("extraction_failed" if step == 0 else None)
        assert not graph.job.state.complete
    assert graph.job.state.stagnant == 1
    assert graph.pages[0]["sections"][0]["error"] == "timeout"
    assert graph.pages[1]["duplicates"] == 0
    assert graph.job.model_calls == 2


@pytest.mark.parametrize("used", [0, 49])
async def test_section_limits_and_coverage(monkeypatch, used):
    graph = replay(monkeypatch, [response('{"facts":[]}') for _ in range(4)])
    source = paste("Loaf $8\n" * 100)
    graph.job.model_calls = used
    graph.job.state.processing = UUID(source.doc_id)
    monkeypatch.setattr(
        "app.workflows.business_collection.load_source", AsyncMock(return_value=source)
    )
    monkeypatch.setattr("app.workflows.business_collection.save", AsyncMock())
    await graph.evaluate({"phase": "extract"})
    state = graph.job.state
    assert graph.job.model_calls == min(50, used + 4)
    assert state.stagnant == 0 and state.readable == 1
    assert len(state.facts) == 1 and state.facts[0].name == "Loaf"
    assert state.omitted_lines == 10 and state.skipped["section_limit"] == 1
    assert state.skipped["call_limit"] == (3 if used else 0)
    assert not outcome(graph.job) and state.complete is False
    assert page_miss(graph.pages[0], [98]) == "outside_processed_sections"
    assert page_miss(graph.pages[0], [0]) == "no_proposals"


@pytest.mark.parametrize("failure", ["timeout", "malformed"])
async def test_verified_rules_survive_failure(monkeypatch, failure):
    bad = response('{"facts":[{"bad":true}]}')
    graph = replay(
        monkeypatch, [httpx.ReadTimeout("timeout")] if failure == "timeout" else [bad, bad]
    )
    source = paste("416-555-0123")
    plan = plan_sections(source, 9000)
    monkeypatch.setattr("app.workflows.business_collection.save", AsyncMock())
    await graph.process_page(source, plan)
    assert graph.job.state.facts[0].standard_value == "4165550123"
    assert graph.job.model_calls == 1
    assert graph.measurements.trace[0]["attempts"] == (1 if failure == "timeout" else 2)
    assert plan.outcomes == ["timeout" if failure == "timeout" else "invalid_response"]
    assert not outcome(graph.job) and not graph.job.state.complete
    await graph.process_page(source, plan)
    assert len(graph.job.state.locations.provisional) == 1
