"""Propose literal candidates only from the same bounded lines as the model."""

import re
from collections.abc import Iterator

from app.agents.fact_extractor import Pair, Proposal
from app.business.evidence import described_item, suspicious, title_name, validate
from app.business.extractor import Extraction
from app.business.locations import address
from app.business.models import Source
from app.business.normalize import hours
from app.business.sections import PagePlan

CONTACT = re.compile(
    r"(?:(?:phone|tel|call us|call|email|e-mail)[: ]+)?"
    r"(?P<value>[\w.+-]+@[\w.-]+\.\w+|\+?\d?[ (]*\d{3}[ ).-]+\d{3}[ .-]+\d{4})",
    re.I,
)
AMOUNT = r"(?:[$€£]\s*\d+(?:\.\d{2})?|\d+\.\d{2})"
ITEM = re.compile(rf"([\w'’ &-]{{2,100}}?)\s+({AMOUNT})")


def candidates(source: Source, i: int, start: int) -> Iterator[Proposal]:
    lines = source.sentences
    line = lines[i]
    if i == source.title_index:
        name = title_name(source)
        if name and len(name) <= 200:
            yield Proposal(category="basics", name="name", value=name, sentence_ids=[i])
        return
    if len(line) > 500 or not line.strip():
        return
    if item := described_item(lines, i, start):
        yield Proposal(category="menu", name=item, value=item, sentence_ids=[i])
    elif contact := CONTACT.fullmatch(line):
        value = contact["value"].strip()
        yield Proposal(
            category="basics",
            name="email" if "@" in value else "phone",
            value=value,
            sentence_ids=[i],
        )
    elif "@" in line and re.search(r"\b(?:contact|email|inquiries)\b", line, re.I):
        for email in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", line):
            yield Proposal(category="basics", name="email", value=email, sentence_ids=[i])
    elif address(line):
        yield Proposal(category="basics", name="address", value=line, sentence_ids=[i])
    elif (match := ITEM.fullmatch(line)) and not re.search(
        r"\b(?:fee|deposit|minimum|discount|tax|tip|gift card|shipping|delivery)\b", line, re.I
    ):
        yield Proposal(category="menu", name=match[1], value=match[2], sentence_ids=[i])
    elif i > start and re.fullmatch(AMOUNT, line) and 0 < len(lines[i - 1].strip()) <= 100:
        yield Proposal(
            category="menu", name=lines[i - 1], value=line, evidence=[Pair(item=i - 1, price=i)]
        )
    else:
        try:
            hours(line)
        except ValueError:
            return
        yield Proposal(category="hours", name="hours", value=line, sentence_ids=[i])


def scan(source: Source, plan: PagePlan) -> Extraction:
    result = Extraction(source_id=source.doc_id)
    if source.read_status != "ok":
        return result
    for section in plan.sections:
        allowed = range(section.start, section.end)
        for i in range(section.fresh, section.end):
            if suspicious(source.sentences[i]):
                continue
            for candidate in candidates(source, i, section.start):
                result.proposed += 1
                try:
                    facts = validate(
                        source,
                        candidate,
                        set(),
                        allowed=allowed,
                        fresh=section.fresh,
                        rejected_groups=result.rejected_groups,
                    )
                except ValueError as exc:
                    result.rejected[str(exc)] += 1
                else:
                    result.facts.extend(facts)
                    result.accepted += 1
    return result
