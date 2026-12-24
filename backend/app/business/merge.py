"""Identity, conflicts and evidence union for collected and owner-entered facts."""

import json
from collections import defaultdict
from collections.abc import Iterable
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import Field

from app.business.models import Fact, LineProof


class DraftFact(Fact):
    id: UUID = Field(default_factory=uuid4)
    origin: str = "found"
    changed_by: str = "reader"


def canonical(value: str) -> str:
    return " ".join(value.casefold().split())


def group(fact: Fact) -> str:
    value = fact.standard_value
    name = canonical(fact.name)
    scope = ""
    if fact.category == "menu":
        scope = str(value.get("currency")) if isinstance(value, dict) else "item"
    elif (
        name in {"phone", "email", "delivery provider", "awards", "specialties"}
        or fact.category == "other"
    ):
        scope = canonical(str(value))
    raw = json.dumps([fact.category, name, scope])
    return sha256(raw.encode()).hexdigest()[:24]


def identity(fact: Fact) -> tuple[str, str]:
    value = fact.standard_value
    return group(fact), canonical(json.dumps(value, sort_keys=True, ensure_ascii=False))


def union_evidence(current: Fact, other: Fact) -> None:
    if current.evidence_groups or other.evidence_groups:
        proofs = [
            group
            for fact in (current, other)
            for group in (fact.evidence_groups or [LineProof(line=ref) for ref in fact.citations])
        ]
        current.evidence_groups = list(dict.fromkeys(proofs))
    current.citations = list(dict.fromkeys(current.citations + other.citations))


def merge(facts: Iterable[Fact]) -> list[Fact]:
    unique: dict[tuple[str, str], Fact] = {}
    for fact in facts:
        key = identity(fact)
        if key in unique:
            union_evidence(unique[key], fact)
        else:
            unique[key] = fact.model_copy(deep=True)
    return list(unique.values())


def conflicts(facts: Iterable[Fact]) -> dict[str, list[Fact]]:
    groups: dict[str, list[Fact]] = defaultdict(list)
    for fact in merge(facts):
        groups[group(fact)].append(fact)
    return {k: v for k, v in groups.items() if len(v) > 1}
