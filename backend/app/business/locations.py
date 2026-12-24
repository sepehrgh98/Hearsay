"""Bind each proof to explicit evidence on its own source before merging facts."""

import re
from collections import Counter
from uuid import uuid4

from pydantic import BaseModel, Field

from app.business.evidence import suspicious
from app.business.merge import merge, union_evidence
from app.business.models import Fact, LineProof, Source

ALIASES = {
    "street": "st",
    "avenue": "ave",
    "boulevard": "blvd",
    "road": "rd",
    "drive": "dr",
    "lane": "ln",
    "place": "pl",
    "court": "ct",
    "parkway": "pkwy",
    "terrace": "ter",
    "east": "e",
    "west": "w",
    "north": "n",
    "south": "s",
}
STREET = re.compile(
    r"(?:address:\s*)?(\d+[a-z]?)\s+([\w'’-]+(?:\s+[\w'’-]+){0,6})\s+"
    r"(street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|lane|ln|place|pl|"
    r"court|ct|parkway|pkwy|terrace|ter|way|square|trail|highway|crescent|cres)"
    r"(?:\s+(east|west|north|south|[ewns]))?"
    r"(?:,?\s+(?:unit\s*|suite\s*|#)([\w-]+))?"
    r"(?:,\s*([a-zÀ-ÿ' -]{2,45})(?:,\s*(?:on|ontario|bc|qc|ab|canada))?"
    r"(?:,?\s+[a-z]\d[a-z]\s*\d[a-z]\d)?(?:,\s*canada)?)?",
    re.I,
)
BOUNDARY = re.compile(
    r"^(?:footer|copyright|©|privacy|follow us|subscribe|newsletter|"
    r"all locations|our locations|locations|contact us|branch:|location:|find us|social media|"
    r".{1,50} (?:location|branch)|\d+\s+\w+.*(?:street|avenue|road|blvd)\b)",
    re.I,
)
MULTIPLE = re.compile(
    r"\b(?:our locations|locations and hours|all (?:our )?(?:locations|branches)|"
    r"(?:two|three|several|multiple|\d+) (?:branches|locations))\b",
    re.I,
)
GLOBAL = re.compile(r"\b(?:at |across )?all (?:our )?(?:locations|branches)\b", re.I)


class Address(BaseModel, frozen=True):
    street: str
    unit: str = ""
    city: str = ""

    def matches(self, other: "Address") -> bool:
        return (
            self.street == other.street
            and self.unit == other.unit
            and (not self.city or not other.city or self.city == other.city)
        )


def address(line: str) -> Address | None:
    if len(line) > 180 or suspicious(line):
        return None
    match = STREET.fullmatch(" ".join(line.replace(".", "").strip(" \u200b").casefold().split()))
    if not match:
        return None
    number, name, suffix, direction, unit, city = match.groups("")
    if city in {"unit", "suite"}:
        return None
    street = " ".join(
        [number, name, ALIASES.get(suffix, suffix), ALIASES.get(direction, direction)]
    ).strip()
    return Address(street=street, unit=unit, city=city.strip())


class Candidate(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    label: str
    key: Address
    citation: str


class ScopedFact(BaseModel):
    fact: Fact
    anchor: Address | None = None
    shared: bool = False
    meal: str = ""
    block: int = -1


def meal_at(lines: list[str], i: int) -> tuple[str, int]:
    """Recognize only continuous meal headings or consecutive prefixed schedules."""
    inline = re.compile(r"^(lunch|brunch|dinner)\s*-\s*", re.I)
    if match := inline.match(lines[i]):
        start = i
        while start > 0 and i - start < 2 and inline.match(lines[start - 1]):
            start -= 1
        return match[1].lower(), start
    if i and lines[i - 1].lower() in {"lunch", "brunch", "dinner"}:
        start = i - 1
        if start >= 2 and lines[start - 2].lower() in {"lunch", "brunch", "dinner"}:
            start -= 2
        return lines[i - 1].lower(), start
    return "", -1


def schedules(selected: list[ScopedFact]) -> list[Fact]:
    """Only combine complementary, non-overlapping services after branch selection."""
    result: list[Fact] = []
    blocks: dict[tuple[str, int, str, str | None], list[ScopedFact]] = {}
    for entry in selected:
        fact = entry.fact
        proof = (fact.evidence_groups or [None])[0]
        if not entry.meal or not isinstance(proof, LineProof):
            result.append(fact)
            continue
        key = (proof.line.rsplit(":", 1)[0], entry.block, fact.name, proof.location)
        blocks.setdefault(key, []).append(entry)
    for entries in blocks.values():
        facts = merge(e.fact for e in entries)
        meals = {e.meal for e in entries}
        if len(facts) != 2 or meals not in ({"lunch", "dinner"}, {"brunch", "dinner"}):
            result.extend(facts)
            continue
        first = next(e.fact.model_copy(deep=True) for e in entries if e.meal != "dinner")
        second = next(e.fact for e in entries if e.meal == "dinner")
        if len({(e.meal, tuple(e.fact.citations)) for e in entries}) != 2:
            result.extend(facts)
            continue
        a, b = first.standard_value, second.standard_value
        if (
            isinstance(a, list)
            and isinstance(b, list)
            and len(a) == len(b) == 1
            and a[0]["open"] < a[0]["close"] <= b[0]["open"] < b[0]["close"]
        ):
            first.standard_value = a + b
            first.display_value += " / " + second.display_value
            union_evidence(first, second)
            result.append(first)
        else:
            result.extend(facts)
    return collapse_addresses(merge(result))


def collapse_addresses(facts: list[Fact]) -> list[Fact]:
    """Keep a directly quoted short form with all compatible proofs."""
    groups: dict[tuple[str, str], list[tuple[Address, Fact]]] = {}
    others = []
    for fact in facts:
        key = (
            address(fact.display_value)
            if fact.category == "basics" and fact.name == "address"
            else None
        )
        if not key:
            others.append(fact)
            continue
        groups.setdefault((key.street, key.unit), []).append((key, fact))
    for rows in groups.values():
        cities = {key.city for key, _ in rows if key.city}
        codes = {
            m[0].replace(" ", "").upper()
            for _, fact in rows
            if (m := re.search(r"\b[a-z]\d[a-z]\s*\d[a-z]\d\b", fact.display_value, re.I))
        }
        provinces = {
            m[1].casefold().replace("ontario", "on")
            for _, fact in rows
            if (m := re.search(r",\s*(on|ontario|bc|qc|ab)\b", fact.display_value, re.I))
        }
        if len(cities) > 1 or len(codes) > 1 or len(provinces) > 1:
            others.extend(fact for _, fact in rows)
            continue
        ordered = sorted((fact for _, fact in rows), key=lambda f: len(f.display_value))
        for other in ordered[1:]:
            union_evidence(ordered[0], other)
        others.append(ordered[0])
    return others


class Locations(BaseModel):
    target: Address | None = None
    revision: int = 0
    multiple: bool = False
    choices: list[Candidate] = Field(default_factory=list)
    provisional: list[ScopedFact] = Field(default_factory=list)
    counts: Counter[str] = Field(default_factory=Counter)

    def discover(self, source: Source) -> None:
        if source.read_status != "ok":
            return
        for i, line in enumerate(source.sentences):
            if i == source.title_index or len(line) > 500 or suspicious(line):
                continue
            if MULTIPLE.search(line):
                self.multiple = True
            key = address(line)
            if not key:
                continue
            if self.target and not self.target.matches(key):
                self.multiple = True
            if any(c.key == key or (not key.city and c.key.matches(key)) for c in self.choices):
                continue
            if any(not c.key.matches(key) for c in self.choices):
                self.multiple = True
            if key.city:
                self.choices = [c for c in self.choices if c.key.city or not c.key.matches(key)]
            if len(self.choices) < 100:
                self.choices.append(
                    Candidate(label=line, key=key, citation=f"[{source.doc_id}:{i}]")
                )
            else:
                self.multiple = True

    def eligible(self, *, planning: bool = False) -> list[Fact]:
        selected = []
        target_cities = {
            c.key.city
            for c in self.choices
            if self.target and self.target.matches(c.key) and c.key.city
        }
        counts: Counter[str] = Counter()
        for entry in self.provisional:
            if entry.shared:
                result = "business_wide"
            elif self.target and entry.anchor:
                result = "selected" if self.target.matches(entry.anchor) else "other"
                if result == "selected" and (
                    len(target_cities) > 1
                    or any(
                        self.target.matches(c.key)
                        and not entry.anchor.matches(c.key)
                        or entry.anchor.matches(c.key)
                        and not self.target.matches(c.key)
                        for c in self.choices
                    )
                ):
                    result = "uncertain"
            elif self.multiple or (
                self.target
                and self.choices
                and not any(self.target.matches(c.key) for c in self.choices)
            ):
                result = "uncertain"
            elif planning:
                continue
            else:
                result = "single"
            counts[result] += 1
            if result not in {"uncertain", "other"}:
                selected.append(entry)
        if not planning:
            self.counts = counts
        return schedules(selected)


def anchor_for(lines: list[str], index: int) -> tuple[int, Address] | None:
    # Only a short, uninterrupted block after a street address is attributable.
    for pos in range(index, max(-1, index - 17), -1):
        line = lines[pos]
        if suspicious(line):
            return None
        key = address(line)
        if key:
            if pos != index and (
                (pos and address(lines[pos - 1]))
                or (pos + 1 < len(lines) and address(lines[pos + 1]))
            ):
                return None
            return pos, key
        if BOUNDARY.search(line) or MULTIPLE.search(line):
            return None
    return None


def bind(source: Source, fact: Fact) -> list[ScopedFact]:
    result = []
    for proof in fact.evidence_groups or []:
        refs = [proof.line] if isinstance(proof, LineProof) else [proof.item, proof.price]
        i = int(refs[0].rsplit(":", 1)[1][:-1])
        line = source.sentences[i]
        shared = (fact.category in ("services", "dietary") and bool(GLOBAL.search(line))) or (
            fact.category == "about"
            and fact.name == "year opened"
            and bool(
                re.search(r"\b(?:company|brand|business) (?:was )?(?:founded|opened)\b", line, re.I)
            )
        )
        anchor = None if shared else anchor_for(source.sentences, i)
        if fact.category == "basics" and fact.name == "name" and i + 1 < len(source.sentences):
            following = address(source.sentences[i + 1])
            if following:
                # A name introduces the next address, never the end of the previous block.
                directory = i + 2 < len(source.sentences) and address(source.sentences[i + 2])
                anchor = None if directory else (i + 1, following)
        if fact.category == "basics" and fact.name == "address":
            proposed = address(fact.display_value)
            if not anchor or anchor[0] != i or not proposed or not anchor[1].matches(proposed):
                continue
        if anchor:
            ref = f"[{source.doc_id}:{anchor[0]}]"
            proof = proof.model_copy(update={"location": ref})
            refs = list(dict.fromkeys([ref, *refs]))
        meal, block = meal_at(source.sentences, i) if fact.category == "hours" else ("", -1)
        result.append(
            ScopedFact(
                meal=meal,
                block=block,
                fact=fact.model_copy(update={"citations": refs, "evidence_groups": [proof]}),
                anchor=anchor[1] if anchor else None,
                shared=shared,
            )
        )
    return result
