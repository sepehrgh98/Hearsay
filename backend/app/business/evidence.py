"""Validate model proposals against source text before normalizing."""

import re
from collections import Counter
from urllib.parse import urlsplit

from app.agents.fact_extractor import Proposal
from app.business.catalog import DIETARY, SERVICES
from app.business.models import Fact, LineProof, PriceProof, Source, StandardValue
from app.business.normalize import PRICE, hours, price, quoted_price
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
    if not PHONE.fullmatch(value.removeprefix("(")):
        raise ValueError
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        raise ValueError
    return ("+" if value.startswith("+") else "") + digits


HEADING = re.compile(
    r"(?:(?:our|fresh|seasonal|daily|all day) )?(?:breakfast|brunch|lunch|dinner|drinks|"
    r"desserts?|pastries|coffee menu|hours|locations?|contact(?: us)?|starters|mains|"
    r"sides|specials|beverages|sandwiches|baked goods|food|prices?|home|about(?: us)?|"
    r"shop|reservations|delivery|pickup|takeout|catering|small|medium|large)|"
    r".*\b(?:menu|download|pdf|order online|order now|view all|click here|add to cart)\b.*",
    re.I,
)
MENU_CONTEXT = re.compile(
    r"(?:menu|breakfast|brunch|lunch|dinner|drinks|desserts?|pastries|starters|mains|sides):?", re.I
)


def check_item(name: str) -> None:
    if HEADING.fullmatch(name.rstrip(":")) or not any(c.isalpha() for c in name):
        raise ValueError("heading_as_item")
    if NEGATIVE.search(name) or re.search(
        r"[/|$€£]|\b(?:or|from|starting at|to)\b|https?:", name, re.I
    ):
        raise ValueError("ambiguous_pair")


def availability(line: str, key: str) -> bool:
    line = re.sub(r" (?:at|across) all (?:our )?(?:locations|branches)[.!]?$", "", line, flags=re.I)
    subject = re.escape(key)
    if not contains(line, key):
        raise ValueError("unsupported_scope")
    phrase = rf"{subject}(?: options?)?"
    if NEGATIVE.search(line):
        if re.fullmatch(
            rf"(?:no {phrase}(?: available)?|{phrase} (?:is |are )?(?:not available|unavailable)|"
            rf"we (?:do not|don't) (?:offer|provide|accept) {phrase})[.!]?",
            line,
            re.I,
        ):
            return False
        raise ValueError("unsupported_scope")
    if key == "pickup" and re.fullmatch(r"pickup only[.!]?", line, re.I):
        return True
    if key == "reservations" and re.fullmatch(
        r"reservations (?:are )?(?:recommended|welcome|accepted)[.!]?", line, re.I
    ):
        return True
    if re.fullmatch(
        rf"(?:(?:we )?(?:offer|provide|accept) {phrase}|"
        rf"(?:free )?{phrase} (?:is |are )?(?:available|included|offered)|"
        rf"{subject} options|{subject}: yes)[.!]?",
        line,
        re.I,
    ):
        return True
    raise ValueError("unsupported_scope")


def title_name(source: Source) -> str:
    if source.address and urlsplit(source.address).path.strip("/"):
        return ""
    first = re.split(r"\s+[|–—-]\s+", " ".join(source.title.split()), maxsplit=1)[0]
    for line in source.sentences:
        about = re.fullmatch(r"About (.{2,100})", line, re.I)
        if (
            about
            and not suspicious(line)
            and first.casefold().startswith(about[1].casefold() + " ")
        ):
            return first[: len(about[1])]
    return re.sub(r"\s+\(\d{3}\)\s*\d{3}-\d{4}$", "", first)


DESCRIPTION = re.compile(r"([^()\d$€£]{2,100}?)\s+\(([^()$€£\d]{10,})\)?[.]?")
FOOD_SECTION = re.compile(
    r"(?:food|(?:hot |iced )?(?:signature )?drinks|"
    r"sandwiches|pastries|breakfast|lunch|dinner|menu):?",
    re.I,
)


def described_item(lines: list[str], index: int, start: int) -> str | None:
    """Only recognize an unpriced item in a short, uninterrupted menu block."""
    match = DESCRIPTION.fullmatch(lines[index])
    if not match or len(match[2].split()) < 3 or not re.search(r"[a-z]", match[1], re.I):
        return None
    if re.search(
        r"\b(?:sizes?|choose|options?|small|medium|large|available|add|or)\b", match[2], re.I
    ):
        return None
    for pos in range(index - 1, max(start - 1, index - 6), -1):
        previous = lines[pos]
        if suspicious(previous):
            break
        if FOOD_SECTION.fullmatch(previous):
            return match[1].strip()
        if not DESCRIPTION.fullmatch(previous) and not re.fullmatch(r"(?:[A-Z]\.){2,6}", previous):
            break
    return None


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
        check_item(p.name)
        if line.casefold() == key == value.casefold():
            return {p.name: value}
        if not re.fullmatch(re.escape(p.name) + r"[\s.:…–—-]+" + re.escape(value), line, re.I):
            raise ValueError("price_mismatch")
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
        if bool(NEGATIVE.search(value)) == answer:
            raise ValueError("negation_mismatch")
        if value.casefold() != key and availability(value, key) != answer:
            raise ValueError("negation_mismatch")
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
        if key == "name" and (
            HEADING.fullmatch(value)
            or re.fullmatch(
                r"locations?|hours|home|menu|contact(?: us)?|about(?: us)?|find us",
                value.strip(" .!:"),
                re.I,
            )
        ):
            raise ValueError("unsupported_scope")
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


def check_ids(
    source: Source, ids: list[int], blocked: set[int], allowed: range | None, fresh: int
) -> None:
    if not ids or any(i < 0 or i >= len(source.sentences) for i in ids):
        raise ValueError("invalid_citation")
    if allowed is not None and any(i not in allowed for i in ids):
        raise ValueError("outside_section")
    if blocked.intersection(ids) or any(suspicious(source.sentences[i]) for i in ids):
        raise ValueError("suspicious_instruction")
    if not any(i >= fresh for i in ids):
        raise ValueError("context_only")


def split_price(
    source: Source,
    p: Proposal,
    blocked: set[int],
    allowed: range | None,
    fresh: int,
    rejected: Counter[str],
) -> Fact:
    if p.category != "menu" or p.sentence_ids:
        raise ValueError("invalid_schema")
    proofs = []
    last = "invalid_schema"
    for pair in p.evidence:
        try:
            if pair is None:
                raise ValueError("invalid_schema")
            i, j = pair.item, pair.price
            check_ids(source, [i, j], blocked, allowed, fresh)
            if source.title_index in (i, j):
                raise ValueError("unsupported_scope")
            if j != i + 1:
                raise ValueError("ambiguous_pair")
            item, amount = source.sentences[i], source.sentences[j]
            check_item(item)
            if item.casefold() != p.name.casefold():
                raise ValueError("ambiguous_pair")
            if j + 1 < len(source.sentences) and PRICE.fullmatch(source.sentences[j + 1]):
                raise ValueError("ambiguous_pair")
            quoted_price(amount, p.value)
        except ValueError as exc:
            last = str(exc) or "price_mismatch"
            rejected[last] += 1
            continue
        proof = PriceProof(item=f"[{source.doc_id}:{i}]", price=f"[{source.doc_id}:{j}]")
        if proof not in proofs:
            proofs.append(proof)
    if not proofs:
        raise ValueError(last)
    return Fact(
        category="menu",
        name=p.name,
        display_value=p.value,
        standard_value=price(p.value),
        citations=[ref for proof in proofs for ref in (proof.item, proof.price)],
        evidence_groups=proofs,
    )


def special_schedule(lines: list[str], index: int) -> bool:
    """Don't promote exceptional hours or the first half of a split schedule."""
    for line in reversed(lines[max(0, index - 8) : index]):
        if re.fullmatch(r"(?:regular|business|opening|store) hours:?", line, re.I):
            break
        if re.search(
            r"\b(?:holidays?|special hours|exceptions?|temporary hours|"
            r"pickup hours|delivery hours|christmas|thanksgiving)\b",
            line,
            re.I,
        ):
            return True
    return index + 1 < len(lines) and bool(
        re.fullmatch(
            r"\d{1,2}(?::\d{2})?\s*(?:[ap]m)?\s*[-–—]\s*\d{1,2}(?::\d{2})?\s*(?:[ap]m)?",
            lines[index + 1],
            re.I,
        )
    )


def validate(
    source: Source,
    p: Proposal,
    blocked: set[int],
    *,
    allowed: range | None = None,
    fresh: int = 0,
    rejected_groups: Counter[str] | None = None,
) -> list[Fact]:
    if p.evidence:
        return [
            split_price(
                source,
                p,
                blocked,
                allowed,
                fresh,
                rejected_groups if rejected_groups is not None else Counter(),
            )
        ]
    ids = list(dict.fromkeys(p.sentence_ids))
    check_ids(source, ids, blocked, allowed, fresh)
    if p.category == "hours" and any(special_schedule(source.sentences, i) for i in ids):
        raise ValueError("unsupported_scope")
    if source.title_index in ids and (
        p.category != "basics" or p.name != "name" or not contains(source.title, p.value)
    ):
        raise ValueError("unsupported_scope")
    try:
        results = []
        for i in ids:
            line = source.sentences[i]
            if i == source.title_index:
                line = title_name(source)
                if re.fullmatch(
                    r"home|menu|contact(?: us)?|about(?: us)?|locations?|shop|reservations",
                    line,
                    re.I,
                ):
                    raise ValueError("unsupported_scope")
            if (
                p.category == "menu"
                and p.name == p.value
                and p.name
                == described_item(source.sentences, i, allowed.start if allowed is not None else 0)
            ):
                line = p.name
            results.append(normalize(p, line))
        if any(result != results[0] for result in results):
            raise ValueError
        if p.category == "menu" and p.name.casefold() == p.value.casefold():
            for i in ids:
                if not described_item(
                    source.sentences, i, allowed.start if allowed is not None else 0
                ) and (
                    i == 0
                    or (allowed is not None and i - 1 not in allowed)
                    or not MENU_CONTEXT.fullmatch(source.sentences[i - 1])
                ):
                    raise ValueError("insufficient_context")
                if i + 1 < len(source.sentences) and PRICE.fullmatch(source.sentences[i + 1]):
                    raise ValueError("price_mismatch")
    except ValueError as exc:
        raise ValueError(str(exc) or "unsupported_value") from None
    citations = [f"[{source.doc_id}:{i}]" for i in ids]
    return [
        Fact(
            category=p.category,
            name=name,
            display_value=p.value,
            standard_value=value,
            citations=citations,
            evidence_groups=[LineProof(line=ref) for ref in citations],
        )
        for name, value in results[0].items()
    ]
