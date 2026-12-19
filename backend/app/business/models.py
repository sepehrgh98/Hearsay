from hashlib import sha256
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.retrieval.corpus import Document


class Source(Document):
    doc_id: str = Field(default_factory=lambda: str(uuid4()))
    kind: Literal["html", "pdf", "paste"]
    address: str | None = None
    warnings: list[str] = Field(default_factory=list)
    read_status: Literal["ok", "failed", "empty"] = "ok"

    @property
    def fingerprint(self) -> str:
        return sha256("\n".join(self.sentences).encode()).hexdigest()


type StandardValue = str | bool | dict[str, str | None] | list[dict[str, str]]


class LocationProof(BaseModel, frozen=True, extra="forbid"):
    location: str | None = Field(default=None, exclude_if=lambda v: v is None)


class LineProof(LocationProof, frozen=True):
    line: str


class PriceProof(LocationProof, frozen=True):
    item: str
    price: str


type EvidenceGroup = LineProof | PriceProof


class Fact(BaseModel):
    category: str
    name: str
    display_value: str
    standard_value: StandardValue
    citations: list[str] = Field(min_length=1)
    evidence_groups: list[EvidenceGroup] | None = Field(
        default=None, exclude_if=lambda groups: groups is None
    )
    status: Literal["found"] = "found"
