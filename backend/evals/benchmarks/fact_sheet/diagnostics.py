"""Local replay measurements. Never retain prompts, response bodies or exception messages."""

import asyncio
import hashlib
import json
import platform
import re
import subprocess
from pathlib import Path
from time import perf_counter
from typing import Any

import httpx
from ollama import ChatResponse
from pydantic import BaseModel

from app.agents.collection_planner import CollectionPlanner
from app.agents.fact_extractor import FactExtractor
from app.business.sections import MAX_CHARS, MAX_LINES, OUTPUT_TOKENS, OVERLAP, PAGE_CALLS
from app.core.config import Settings
from app.llm.base import LLMResponse, ModelTier
from app.llm.context import llm_call_context
from app.llm.ollama import OllamaClient
from app.workflows.business_collection import MAX_CALLS, MAX_PAGES

from .snapshot import RESULTS, ROOT

type Row = dict[str, Any]


def directory(name: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name):
        raise ValueError("Use a short run name with letters, numbers, underscores or hyphens")
    return RESULTS / "runs" / name


async def manifest(config: Settings) -> Row:
    async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
        response = await client.get(config.ollama_host + "/api/tags")
        response.raise_for_status()
        models = {m["name"]: m["digest"] for m in response.json()["models"]}
    prompts = ROOT.parent / "app/agents/prompts"
    return dict(
        version=2,
        sections=dict(
            lines=MAX_LINES,
            characters=MAX_CHARS,
            output=OUTPUT_TOKENS,
            overlap=OVERLAP,
            calls=PAGE_CALLS,
        ),
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        changes=hashlib.sha256(
            subprocess.check_output(["git", "diff", "HEAD", "--", "app", "evals"], cwd=ROOT.parent)
        ).hexdigest(),
        platform=platform.system(),
        machine=platform.machine(),
        model_digest=models[config.ollama_fast_model],
        settings=config.model_dump(
            include={
                "ollama_fast_model",
                "ollama_temperature",
                "ollama_seed",
                "ollama_num_ctx",
                "ollama_think",
                "llm_timeout_seconds",
                "llm_max_tokens",
            }
        ),
        pages=MAX_PAGES,
        calls=MAX_CALLS,
        prompts={
            a.name: dict(
                version=a.prompt_version,
                files={
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (prompts / a.name).glob("*.txt")
                },
            )
            for a in (CollectionPlanner, FactExtractor)
        },
    )


class MeasuredOllama(OllamaClient):
    """One serial replay client per business. Keep attempts separate from ledger calls."""

    def __init__(self, config: Settings):
        super().__init__(config)
        self.trace: list[Row] = []

    async def generate_structured[S: BaseModel](
        self, prompt: str, schema: type[S], *, system: str | None = None, tier: ModelTier = "fast"
    ) -> LLMResponse[S]:
        row: Row = dict(
            agent=llm_call_context.get().agent,
            characters=len(prompt) + len(system or ""),
            attempts=0,
            error=None,
        )
        self.trace.append(row)
        start = perf_counter()
        try:
            return await super().generate_structured(prompt, schema, system=system, tier=tier)
        except (Exception, asyncio.CancelledError) as exc:
            row["error"] = (
                "timeout"
                if isinstance(exc.__cause__, httpx.TimeoutException)
                else type(exc).__name__
            )
            raise
        finally:
            row["elapsed_ms"] = round((perf_counter() - start) * 1000)
            row["retries"] = max(0, row["attempts"] - 1)

    async def _call(
        self, model: str, prompt: str, system: str | None, json_schema: dict[str, Any] | None
    ) -> tuple[ChatResponse, float]:
        self.trace[-1]["attempts"] += 1
        return await super()._call(model, prompt, system, json_schema)


def stages(report: Row) -> Row:
    pages = report["trace"]["pages"]
    totals = {
        key: sum(page.get(key, 0) for page in pages)
        for key in ("submitted", "blocked", "proposed", "accepted", "normalized", "duplicates")
    }
    return dict(
        **totals,
        discovered=len(report["discovered"]),
        selected=len(report["read"]),
        readable=sum(p["status"] == "ok" for p in pages),
        published=0 if report["error"] else len(report["state"]["facts"]),
        attempts=sum(c["attempts"] for c in report["trace"]["calls"]),
    )


def page_miss(page: Row, ids: list[int]) -> str:
    if page["status"] != "ok":
        return "read_failed"
    if set(ids) & set(page["blocked_ids"]):
        return "blocked_evidence"
    if "sections" in page:
        matches = [
            s
            for s in page["sections"]
            if all(s["start"] <= i < s["end"] for i in ids) and any(i >= s["fresh"] for i in ids)
        ]
        if not matches:
            return "outside_processed_sections"
        if len(matches) == 1:
            section = matches[0]
            if section.get("error"):
                return section["error"]
            if section.get("proposed") == 0:
                return "no_proposals"
        return "unknown"
    if page.get("error"):
        return page["error"]
    if page.get("proposed") == 0:
        return "no_proposals"
    return "unknown"


def proposal_key(row: Row, ids: list[int]) -> str:
    """Attribute only exact proposals on the same evidence. Keep values out of traces."""
    fields = [row["category"], row["name"], row["value"], sorted(ids)]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
