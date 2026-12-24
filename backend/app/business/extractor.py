from collections import Counter
from collections.abc import Callable

from pydantic import BaseModel, Field

from app.agents.fact_extractor import FactExtractor, Proposal
from app.business.evidence import suspicious, validate
from app.business.models import Fact, Source
from app.business.sections import MAX_CHARS, OUTPUT_TOKENS, Section, input_bytes, plan_sections
from app.llm.context import call_context, llm_call_context
from app.observability.client import ObservedClient


class Extraction(BaseModel):
    source_id: str
    facts: list[Fact] = Field(default_factory=list)
    proposed: int = 0
    accepted: int = 0
    rejected_groups: Counter[str] = Field(default_factory=Counter)
    rejected: Counter[str] = Field(default_factory=Counter)
    warnings: list[str] = Field(default_factory=list)


async def extract(
    source: Source,
    client: ObservedClient,
    *,
    section: Section | None = None,
    on_rejection: Callable[[Proposal, str], None] | None = None,
) -> Extraction:
    report = Extraction(source_id=source.doc_id, warnings=source.warnings.copy())
    budget = input_bytes(client)
    if section is None:
        plan = plan_sections(source, budget)
        if plan.blocked:
            report.warnings.append("Skipped possible instructions for AI.")
        if len(plan.sections) > 1 or plan.omitted or plan.oversized:
            raise ValueError("Select one planned section")
        if not plan.sections:
            return report
        section = plan.sections[0]
    text = section.render(source)
    allowed = range(section.start, section.end)
    blocked = {i for i in allowed if suspicious(source.sentences[i])}
    if (
        blocked
        or source.read_status != "ok"
        or len(text.encode()) > budget
        or (len(text) > MAX_CHARS and len(allowed) > 1)
    ):
        raise ValueError("Unsafe or oversized section")
    context = llm_call_context.get()
    with call_context(
        source="eval" if context.source == "eval" else "business", output_limit=OUTPUT_TOKENS
    ):
        response = await FactExtractor(client).run(page=text)
    for proposal in response.content.facts:
        report.proposed += 1
        if proposal is None:
            report.rejected["invalid_schema"] += 1
            continue
        try:
            facts = validate(
                source,
                proposal,
                blocked,
                allowed=allowed,
                fresh=section.fresh,
                rejected_groups=report.rejected_groups,
            )
        except ValueError as exc:
            report.rejected[str(exc)] += 1
            if on_rejection is not None:
                on_rejection(proposal, str(exc))
        else:
            report.accepted += 1
            report.facts.extend(facts)
    return report
