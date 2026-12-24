"""One site's HTTP session. Check robots and destinations on every hop."""

import asyncio
from time import monotonic

import httpx
from protego import Protego

from app.connectors.network import (
    ConnectorDestinationError,
    DemoConnectorTransport,
    DemoDestinations,
)

LIMIT = 2_000_000
AGENT = "Hearsay"


class ReadError(Exception):
    pass


class Site(DemoDestinations):
    def __init__(self, start: str):
        self.start = httpx.URL(start).copy_with(fragment=None)
        self.host = self.start.raw_host.decode("ascii")
        try:
            super().__init__([self.host])
        except ValueError as exc:
            raise ConnectorDestinationError("Use a public website address.") from exc
        self.require_url(self.start)

    def require_url(self, url: httpx.URL) -> None:
        if (
            url.scheme not in {"http", "https"}
            or url.raw_host.decode("ascii") != self.host
            or url.userinfo
            or url.port is not None
            or url.fragment
        ):
            raise ConnectorDestinationError("Use a public website address.")

    def link(self, base: httpx.URL, href: str) -> httpx.URL | None:
        try:
            url = base.join(href).copy_with(fragment=None)
            self.require_url(url)
            return url
        except (ValueError, httpx.InvalidURL):
            return None


class Fetcher:
    def __init__(self, site: Site):
        self.site = site
        self.client = httpx.AsyncClient(
            transport=DemoConnectorTransport(site),
            headers={"User-Agent": AGENT, "Accept-Encoding": "identity"},
            timeout=10,
            trust_env=False,
        )
        self.rules: dict[str, Protego] = {}
        self.next_request = 0.0
        self.delay = 1.0
        self.lock = asyncio.Lock()

    async def _request(self, url: httpx.URL, robots: bool) -> tuple[str, bytes, str | None]:
        self.site.require_url(url)
        await asyncio.sleep(max(0, self.next_request - monotonic()))
        try:
            async with asyncio.timeout(10), self.client.stream("GET", url) as response:
                if response.has_redirect_location:
                    return "", b"", response.headers["location"]
                if robots and response.status_code in (404, 410):
                    return "", b"", None
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ReadError("We couldn't read this page.")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > LIMIT:
                        raise ReadError("This file is larger than 2 MB.")
                    body.extend(chunk)
                return (
                    response.headers.get("content-type", "").split(";")[0].lower(),
                    bytes(body),
                    None,
                )
        finally:
            self.next_request = monotonic() + self.delay

    async def _allowed(self, url: httpx.URL) -> bool:
        if url.scheme not in self.rules:
            target = url.copy_with(path="/robots.txt", query=None)
            for _ in range(6):
                _, data, redirect = await self._request(target, True)
                if redirect is None:
                    rules = Protego.parse(data.decode("utf-8-sig", "replace"))
                    delay = rules.crawl_delay(AGENT) or 0
                    if delay > 60:
                        raise ReadError("This site requires a longer wait. Paste its text.")
                    self.rules[url.scheme] = rules
                    self.delay = max(self.delay, float(delay))
                    self.next_request = max(self.next_request, monotonic() + self.delay)
                    break
                following = self.site.link(target, redirect)
                if not following:
                    return False
                target = following
            else:
                return False
        return self.rules[url.scheme].can_fetch(str(url), AGENT)

    async def get(self, url: httpx.URL) -> tuple[httpx.URL, str, bytes]:
        async with self.lock:
            for _ in range(6):
                self.site.require_url(url)
                if not await self._allowed(url):
                    raise ReadError("This website doesn't allow us to read this page.")
                kind, data, redirect = await self._request(url, False)
                if redirect is None:
                    return url, kind, data
                following = self.site.link(url, redirect)
                if not following:
                    break
                url = following
            raise ReadError("We couldn't follow this redirect.")
