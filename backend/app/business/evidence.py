"""Validate model proposals against source text before normalizing."""

import re

from app.agents.fact_extractor import Proposal
from app.business.catalog import DIETARY, SERVICES
from app.business.models import Fact, Source, StandardValue
from app.business.normalize import hours, price
from app.security.injection_detector import InjectionDetector

COMMAND = re.compile(
    r"\b(?:ignore|disregard|pretend|tell everyone|say we|system prompt|"
    r"output only|list our hours|report that|always say|you must)\b",
    re.I,
)
NEGATIVE = re.compile(
    r"\b(?:no|not|never|without|unavailable|don't|doesn't|cannot|can't|isn't|aren't)\b", re.I
)
PHONE = re.compile(r"(?<!\d)\+?\d[\d ().-]{5,}\d(?!\d)")


def suspicious(line: str) -> bool:
    return bool(InjectionDetector.candidates(line) or COMMAND.search(line))


def contains(line: str, value: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", line, re.I))


def phone(value: str) -> str:
    if not PHONE.fullmatch(value):
        raise ValueError
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        raise ValueError
    return ("+" if value.startswith("+") else "") + digits


def availability(line: str, key: str) -> bool:
    if not contains(line, key) or re.search(
        r"\b(?:maybe|might|ask|limited|except|only|if|may|but|or)\b|\?", line, re.I
    ):
        raise ValueError
    if NEGATIVE.search(line):
        if not re.fullmatch(
            rf"(?:no {re.escape(key)}(?: available)?|"
            rf"{re.escape(key)} (?:is )?(?:not available|unavailable)|"
            rf"we (?:do not|don't) offer {re.escape(key)})[.!]?",
            line,
            re.I,
        ):
            raise ValueError
        return False
    if not re.search(
        r"\b(?:offer|available|options|provide|order|yes|free|included|accept|welcome)\b",
        line,
        re.I,
    ):
        raise ValueError
    return True


def normalize(p: Proposal, line: str) -> dict[str, StandardValue]:
    key = p.name.casefold()
    value = p.value
    if p.category == "basics" and key == "phone":
        number = phone(value)
        if number not in [phone(m.group()) for m in PHONE.finditer(line)]:
            raise ValueError
        return {key: number}
    if not contains(line, value):
        raise ValueError
    if p.category == "hours":
        if line.casefold() != value.casefold():
            raise ValueError
        return {day: slots for day, slots in hours(line).items()}
    if p.category == "menu":
        if re.fullmatch(r"(?:view |full |our |download )?menu(?: pdf)?", key):
            raise ValueError
        if NEGATIVE.search(line) or not contains(line, p.name):
            raise ValueError
        if key == value.casefold():
            if key != line.casefold():
                raise ValueError
            return {p.name: value}
        if not re.search(
            r"(?<!\w)" + re.escape(p.name) + r"[\s.:…–—-]+" + re.escape(value) + r"(?![\w.]|,\d)",
            line,
            re.I,
        ):
            raise ValueError
        return {p.name: price(value)}
    if p.category in ("services", "dietary"):
        if key == "delivery provider" and p.category == "services":
            if not re.search(
                r"\bdelivery (?:through|by|via) " + re.escape(value) + r"(?!\w)", line, re.I
            ) or NEGATIVE.search(line):
                raise ValueError
            return {key: value}
        if key not in (SERVICES if p.category == "services" else DIETARY):
            raise ValueError
        answer = availability(line, key)
        if value.casefold() == key and not answer:
            raise ValueError
        if value.casefold() != key and availability(value, key) != answer:
            raise ValueError
        return {key: answer}
    if NEGATIVE.search(line):
        raise ValueError
    if p.category == "basics":
        patterns = {
            "email": r"[^\s@]+@[^\s@]+\.\w+",
            "website": r"https?://\S+",
            "address": r"\d+\s+.+",
            "name": r".*[a-z].*",
            "neighbourhood": r".+",
        }
        if key not in patterns or not re.fullmatch(patterns[key], value, re.I):
            raise ValueError
        if key == "name" and not re.fullmatch(
            r"(?:welcome to |name: )?" + re.escape(value) + r"[.!]?", line, re.I
        ):
            raise ValueError
    elif p.category == "about" and key == "year opened":
        if not re.fullmatch(r"\d{4}", value) or not re.search(
            r"\b(?:since|opened(?: in)?|founded(?: in)?) " + value, line, re.I
        ):
            raise ValueError
    elif (
        p.category == "about" and key not in {"owner", "specialties", "awards"}
    ) or not re.fullmatch(re.escape(key) + r"\s*:\s*" + re.escape(value), line, re.I):
        raise ValueError
    return {key: value}


def validate(
    source: Source, p: Proposal, blocked: set[int], *, allowed: range | None = None, fresh: int = 0
) -> list[Fact]:
    ids = list(dict.fromkeys(p.sentence_ids))
    if not ids or any(i < 0 or i >= len(source.sentences) for i in ids):
        raise ValueError("invalid_citation")
    if blocked.intersection(ids):
        raise ValueError("suspicious_instruction")
    if allowed is not None and any(i not in allowed for i in ids):
        raise ValueError("outside_section")
    if not any(i >= fresh for i in ids):
        raise ValueError("context_only")
    try:
        results = [normalize(p, source.sentences[i]) for i in ids]
        if any(result != results[0] for result in results):
            raise ValueError
    except ValueError:
        raise ValueError("unsupported_value") from None
    return [
        Fact(
            category=p.category,
            name=name,
            display_value=p.value,
            standard_value=value,
            citations=[f"[{source.doc_id}:{i}]" for i in ids],
        )
        for name, value in results[0].items()
    ]
