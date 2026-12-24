"""Plan bounded, consecutive ranges over the immutable numbered source."""

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.fact_extractor import FactExtractor
from app.business.evidence import suspicious
from app.business.models import Source
from app.observability.client import ObservedClient
from app.security.untrusted import protected_system, untrusted

MAX_LINES = 24
MAX_CHARS = 3000
OVERLAP = 2
PAGE_CALLS = 4
OUTPUT_TOKENS = 1024
TEMPLATE_ALLOWANCE = 512

_HEADING = re.compile(
    r"(?:food|breakfast|lunch|dinner|(?:hot |iced )?(?:signature )?drinks|"
    r"desserts?|pastries|hours|locations?|contact|"
    r"menu|starters|mains|sides):?|(?:location|branch): .{1,100}|page \d+(?: of \d+)?",
    re.I,
)
_PRICE = re.compile(r"[$€£]?\s*\d+(?:[.,]\d{1,2})?")


class Section(BaseModel):
    start: int = Field(ge=0)
    fresh: int
    end: int

    def render(self, source: Source) -> str:
        if not (
            self.start <= self.fresh < self.end <= len(source.sentences)
            and self.end - self.start <= MAX_LINES
            and self.fresh - self.start <= OVERLAP
        ):
            raise ValueError("Invalid section bounds")
        return "\n".join(f"[{i}] {source.sentences[i]}" for i in range(self.start, self.end))


class PagePlan(BaseModel):
    policy: Literal[1] = 1
    fingerprint: str
    sections: list[Section] = Field(default_factory=list, max_length=PAGE_CALLS)
    blocked: int = 0
    oversized: int = 0
    omitted: int = 0
    before: int = 0
    rules_done: bool = False
    outcomes: list[str] = Field(default_factory=list, max_length=PAGE_CALLS)


def input_bytes(client: ObservedClient) -> int:
    """Reserve the rendered envelope, schema and answer before allocating source bytes."""
    agent = FactExtractor(client)
    system, _ = protected_system(agent.system_prompt)
    prompt = agent.build_user_prompt(page=untrusted(""))
    schema = json.dumps(agent.output_schema.model_json_schema())
    return (
        client.context_window
        - OUTPUT_TOKENS
        - TEMPLATE_ALLOWANCE
        - len(agent.output_schema.repair_hint.encode())
        - 1
        - len((system + prompt + schema).encode())
    )


def plan_sections(source: Source, budget: int) -> PagePlan:
    plan = PagePlan(fingerprint=source.fingerprint)
    if source.read_status != "ok":
        return plan
    lines = source.sentences
    # Never carry context across a blocked line, an oversized line or a clear heading.
    floor = 0
    first = 0
    while first < len(lines):
        if suspicious(lines[first]):
            plan.blocked += 1
            first += 1
            floor = first
            continue
        if len(plan.sections) == PAGE_CALLS:
            plan.omitted = len(lines) - first
            break
        if len(f"[{first}] {lines[first]}".encode()) > budget:
            plan.oversized += 1
            first += 1
            floor = first
            continue
        if _HEADING.fullmatch(lines[first]):
            floor = first
        start = max(floor, first - OVERLAP)
        end = first
        boundary = None
        while end < len(lines) and end - start < MAX_LINES:
            if end > first and suspicious(lines[end]):
                break
            candidate = Section(start=start, fresh=first, end=end + 1).render(source)
            if len(candidate) > MAX_CHARS or len(candidate.encode()) > budget:
                if end == first and start < first:
                    start += 1
                    continue
                if end == first:
                    end += 1
                break
            if end > first and _HEADING.fullmatch(lines[end]):
                boundary = end
            end += 1
        if end < len(lines) and not suspicious(lines[end]) and not _HEADING.fullmatch(lines[end]):
            if boundary is not None and end - first >= MAX_LINES // 2:
                end = boundary
            elif end - first > 1 and _PRICE.fullmatch(lines[end]):
                end -= 1
        plan.sections.append(Section(start=start, fresh=first, end=end))
        floor = max(floor, end - OVERLAP)
        for i in range(floor, end):
            if _HEADING.fullmatch(lines[i]):
                floor = i
        first = end
    return plan
