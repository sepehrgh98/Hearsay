import re

import httpx
from bs4 import BeautifulSoup

from app.business.fetch import Site
from app.business.models import Source
from app.business.sentences import numbered


def parse_html(
    site: Site, url: httpx.URL, data: bytes, labels: dict[str, str] | None = None
) -> tuple[Source, list[httpx.URL]]:
    soup = BeautifulSoup(data, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else str(url)
    screen = soup.get_text(" ", strip=True)
    for tag in soup.select(
        "head,title,script,style,template,noscript,svg,[hidden],[aria-hidden=true]"
    ):
        tag.decompose()
    for tag in soup.select("[style]"):
        if re.search(r"(display\s*:\s*none|visibility\s*:\s*hidden)", str(tag.get("style")), re.I):
            tag.decompose()
    links = []
    for anchor in soup.select("a[href]"):
        link = site.link(url, str(anchor["href"]))
        if (
            link
            and link != url
            and not re.search(r"\.(png|jpg|jpeg|gif|webp|zip|mp4)$", link.path, re.I)
        ):
            links.append(link)
            if labels is not None:
                labels.setdefault(str(link), anchor.get_text(" ", strip=True)[:120])
    for row in reversed(soup.select("tr")):
        row.replace_with("\n" + row.get_text(" ", strip=True) + "\n")
    for block in soup.select("br,p,div,li,h1,h2,h3,h4,h5,h6,section,article,footer,header,address"):
        block.insert_before("\n")
        block.insert_after("\n")
    source = Source(kind="html", title=title, address=str(url), sentences=[])
    numbered(source, soup.get_text(" "), screen=screen)
    source.number_title()
    return source, list(dict.fromkeys(links))
