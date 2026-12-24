import asyncio
from collections.abc import AsyncIterator
from subprocess import SubprocessError

import httpx

from app.business.fetch import Fetcher, ReadError, Site
from app.business.html import parse_html
from app.business.models import Source
from app.business.pdf import extract
from app.business.sentences import numbered

_PRIORITY = (
    ("contact", "hours"),
    ("menu", "price", ".pdf"),
    ("about",),
    ("delivery", "service"),
    ("faq",),
)


def priority(url: httpx.URL) -> int:
    return next(
        (i for i, words in enumerate(_PRIORITY) if any(w in url.path.lower() for w in words)),
        len(_PRIORITY),
    )


class Reader:
    """One sequential session. A planner may choose a pending URL instead of the default."""

    def __init__(self, start: str):
        self.site = Site(start)
        self.fetcher = Fetcher(self.site)
        self.pending = {self.site.start: None}
        self.seen: set[httpx.URL] = set()
        self.labels: dict[str, str] = {}
        self.remaining = 25

    async def __aenter__(self) -> "Reader":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.fetcher.client.aclose()

    async def read_page(self, url: httpx.URL) -> Source:
        if not self.remaining or url not in self.pending:
            raise ValueError("Choose an unread page within the page limit.")
        self.remaining -= 1
        del self.pending[url]
        self.seen.add(url)
        pdf = url.path.lower().endswith(".pdf")
        try:
            url, kind, data = await self.fetcher.get(url)
            self.seen.add(url)
            self.pending.pop(url, None)
            pdf = kind == "application/pdf" or data.startswith(b"%PDF-")
            if pdf:
                text = await asyncio.to_thread(extract, data)
                return numbered(
                    Source(kind="pdf", address=str(url), title=url.path, sentences=[]), text
                )
            if kind not in ("text/html", "application/xhtml+xml"):
                raise ReadError("We couldn't read this file type.")
            page, links = await asyncio.to_thread(parse_html, self.site, url, data, self.labels)
            for link in links:
                if link not in self.seen:
                    self.pending[link] = None
            return page
        except ReadError as exc:
            warning = str(exc)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError, SubprocessError):
            warning = (
                "We couldn't read this menu. Paste its text."
                if pdf
                else "We couldn't reach this page."
            )
        return Source(
            kind="pdf" if pdf else "html",
            title=str(url),
            address=str(url),
            sentences=[],
            read_status="failed",
            warnings=[warning],
        )

    async def crawl(self) -> AsyncIterator[Source]:
        while self.remaining and self.pending:
            yield await self.read_page(min(self.pending, key=priority))
