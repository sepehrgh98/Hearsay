"""Capture an independent, bounded same-host graph before either strategy runs."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.business.reader import Reader

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/fact_sheet"
SITES: dict[str, list[str]] = json.loads((DATA / "businesses.json").read_text())
SNAP = ROOT / "snapshots/fact_sheet"
RESULTS = ROOT / "results/fact_sheet"


async def capture(key: str) -> None:
    SNAP.mkdir(parents=True, exist_ok=True)
    target = SNAP / f"{key}.json"
    if target.exists():
        return
    _, start = SITES[key]
    pages = {}
    async with Reader(start) as reader:
        queue = {reader.site.start: None}
        visited: set[httpx.URL] = set()
        while queue and reader.remaining:
            url = next(iter(queue))
            del queue[url]
            if url in visited:
                continue
            reader.pending = {url: None}
            reader.seen = set()
            reader.labels = {}
            source = await reader.read_page(url)
            visited.update(reader.seen)
            links = {str(link): reader.labels.get(str(link), "") for link in reader.pending}
            for link in reader.pending:
                if link not in visited:
                    queue[link] = None
            pages[str(url)] = dict(
                source=source.model_dump(),
                links=links,
                fingerprint=source.fingerprint,
                at=datetime.now(UTC).isoformat(),
            )
            print(
                key,
                len(pages),
                source.read_status,
                len(source.sentences),
                source.warnings,
                flush=True,
            )
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(pages, ensure_ascii=False))
    tmp.replace(target)


async def snapshot(keys: list[str]) -> None:
    await asyncio.gather(*(capture(key) for key in keys))
