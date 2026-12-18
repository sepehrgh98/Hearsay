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
from app.business.sentences import paste
from app.core.config import Settings
from app.llm.base import LLMTransientError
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
    graph = TimedCollection(Mock(), job, ObservedClient(model, Mock(spec=Ledger), config), Mock())
    graph.pages = []
    graph.measurements = model
    return graph


def response(content: str) -> ChatResponse:
    return ChatResponse.model_validate(
        dict(message={"role": "assistant", "content": content}, done=True)
    )


async def test_failed_attempt_is_private(monkeypatch):
    graph = replay(monkeypatch, [httpx.ReadTimeout("secret")])
    with pytest.raises(LLMTransientError):
        await graph.extract_page(paste("Secret bakery"))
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
    graph = replay(monkeypatch, [response("invalid"), response(payload)])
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
        proposed=3,
        accepted=2,
        normalized=2,
        duplicates=1,
        published=1,
        attempts=2,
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
    assert graph.pages[0]["error"] == "timeout"
    assert graph.pages[1]["duplicates"] == 0
    assert graph.job.model_calls == 2
