import re

from app.business.fetch import LIMIT
from app.business.models import Source
from app.security.injection_detector import InjectionDetector


def numbered(source: Source, text: str, *, screen: str = "") -> Source:
    if len(text.encode()) > LIMIT:
        raise ValueError("This file is larger than 2 MB.")
    for line in text.replace("\x00", " ").splitlines():
        clean = " ".join(line.split())
        if clean:
            source.sentences.extend(re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", clean))
    if InjectionDetector.candidates(screen or text) or InjectionDetector.candidates(source.text):
        source.warnings.append("This page may contain instructions for AI.")
    if not source.sentences:
        source.read_status = "empty"
    if source.kind == "pdf" and not source.sentences:
        source.warnings.append("We couldn't read this menu. Paste its text.")
    elif source.kind != "paste" and len(source.text) < 60:
        source.warnings.append("We could read very little from this page.")
    return source


def paste(text: str, title: str = "Pasted text") -> Source:
    return numbered(Source(kind="paste", title=title, sentences=[]), text)
