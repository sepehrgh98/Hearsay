import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from pypdf import PdfWriter

from app.business.fetch import LIMIT, Site
from app.business.reader import Reader
from app.business.sentences import paste
from app.connectors.network import ConnectorDestinationError, DemoConnectorTransport

ROOT = "https://rosa.invalid/"
FIXTURE = Path(__file__).parent / "bakery"


@pytest.fixture(autouse=True)
def no_wait(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())


async def test_bakery(monkeypatch: pytest.MonkeyPatch):
    paths = []

    async def request(self: DemoConnectorTransport, req: httpx.Request):
        assert req.headers["user-agent"] == "Hearsay"
        paths.append(req.url.path)
        file = FIXTURE / (req.url.path.strip("/") or "index.html")
        kind = "application/pdf" if file.suffix == ".pdf" else "text/html"
        return httpx.Response(200, headers={"content-type": kind}, content=file.read_bytes())

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    async with Reader(ROOT) as reader:
        home, contact, menu, pdf, blocked = [page async for page in reader.crawl()]
    assert paths == ["/robots.txt", "/", "/contact.html", "/menu.html", "/menu.pdf"]
    assert home.warnings and "24/7" not in home.text and "fake phone" not in home.text
    assert "We opened in 2015." in home.sentences
    assert "Friday 7am–10pm" in contact.sentences
    assert "Sourdough loaf $8.50" in menu.sentences
    assert pdf.sentences == ["Friday 7am-11pm", "Baguette $4"]
    assert blocked.read_status == "failed" and "allow" in blocked.warnings[0]


async def test_limit_and_choice(monkeypatch: pytest.MonkeyPatch):
    async def request(self: DemoConnectorTransport, req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="".join(f'<a href="/{n}">link</a>' for n in range(30)),
        )

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    async with Reader(ROOT) as reader:
        with pytest.raises(ValueError):
            await reader.read_page(httpx.URL(ROOT + "29"))
        await reader.read_page(reader.site.start)
        assert (await reader.read_page(httpx.URL(ROOT + "29"))).address == ROOT + "29"
        assert len([page async for page in reader.crawl()]) == 23


@pytest.mark.parametrize("target", ["/private", "http://127.0.0.1", "https://other.invalid"])
async def test_redirects(monkeypatch: pytest.MonkeyPatch, target: str):
    async def request(self: DemoConnectorTransport, req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, content=(FIXTURE / "robots.txt").read_bytes())
        assert str(req.url) == ROOT
        return httpx.Response(302, headers={"location": target})

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    async with Reader(ROOT) as reader:
        assert (await reader.read_page(reader.site.start)).read_status == "failed"


async def test_dns(monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(ConnectorDestinationError):
        Site("http://127.0.0.1")
    monkeypatch.setattr(
        asyncio.get_running_loop(),
        "getaddrinfo",
        AsyncMock(return_value=[(0, 0, 0, "", ("127.0.0.1", 80))]),
    )
    async with Reader("http://rosa.invalid") as reader:
        assert (await reader.read_page(reader.site.start)).read_status == "failed"


async def test_unreadable(monkeypatch: pytest.MonkeyPatch):
    buf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(72, 72)
    writer.write(buf)

    async def request(self: DemoConnectorTransport, req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        data = buf.getvalue() if req.url.path == "/menu" else b"x" * (LIMIT + 1)
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=data)

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    async with Reader(ROOT + "menu") as reader:
        assert "Paste" in (await reader.read_page(reader.site.start)).warnings[0]
    async with Reader(ROOT) as reader:
        assert "2 MB" in (await reader.read_page(reader.site.start)).warnings[0]


def test_paste():
    text = "Loaf $8.50\nTea $3"
    source = paste(text)
    assert source.sentences == ["Loaf $8.50", "Tea $3"]
    assert source.fingerprint == paste(text).fingerprint
    assert source.doc_id != paste(text).doc_id
