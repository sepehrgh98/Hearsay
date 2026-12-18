from collections import Counter
from collections.abc import Callable

from pydantic import BaseModel, Field

from app.agents.fact_extractor import FactExtractor, Proposal
from app.business.evidence import suspicious, validate
from app.business.models import Fact, Source
from app.llm.context import call_context, llm_call_context
from app.observability.client import ObservedClient


class Extraction(BaseModel):
    source_id: str
    facts: list[Fact] = Field(default_factory=list)
    proposed: int = 0
    accepted: int = 0
    rejected: Counter[str] = Field(default_factory=Counter)
    warnings: list[str] = Field(default_factory=list)


async def extract(
    source: Source,
    client: ObservedClient,
    *,
    on_rejection: Callable[[Proposal, str], None] | None = None,
) -> Extraction:
    report = Extraction(source_id=source.doc_id, warnings=source.warnings.copy())
    blocked = {i for i, line in enumerate(source.sentences) if suspicious(line)}
    if blocked:
        report.warnings.append("Skipped possible instructions for AI.")
    lines = [f"[{i}] {line}" for i, line in enumerate(source.sentences) if i not in blocked]
    if not lines or source.read_status != "ok":
        return report
    context = llm_call_context.get()
    with call_context(source="eval" if context.source == "eval" else "business"):
        response = await FactExtractor(client).run(page="\n".join(lines))
    for proposal in response.content.facts:
        report.proposed += 1
        if proposal is None:
            report.rejected["invalid_schema"] += 1
            continue
        try:
            facts = validate(source, proposal, blocked)
        except ValueError as exc:
            report.rejected[str(exc)] += 1
            if on_rejection is not None:
                on_rejection(proposal, str(exc))
        else:
            report.accepted += 1
            report.facts.extend(facts)
    return report
