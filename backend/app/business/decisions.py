from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.business.catalog import DIETARY, SERVICES
from app.business.evidence import phone
from app.business.merge import DraftFact, identity
from app.business.models import Source, StandardValue
from app.business.normalize import DAYS, hours, price
from app.storage.business_facts import Sheet, Stale, source_row


class OwnerFact(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    category: Literal["basics", "hours", "menu", "dietary", "services", "about", "other"]
    name: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=500)

    def standard(self) -> StandardValue:
        key = self.name.casefold()
        if self.category == "hours" and key in DAYS:
            return hours(f"{key} {self.value}")[key]
        if self.category == "menu" and self.value != self.name:
            return price(self.value)
        if self.category == "basics" and key == "phone":
            return phone(self.value)
        if self.category in {"services", "dietary"} and key in SERVICES + DIETARY:
            if self.value.lower() not in {"yes", "no"}:
                if self.category == "services":
                    return self.value
                raise ValueError
            return self.value.lower() == "yes"
        return self.value


async def write_owner(sheet: Sheet, body: OwnerFact, fid: UUID | None = None) -> dict[str, int]:
    if fid:
        sheet.fact(fid)
    source = Source(title="Owner", kind="paste", sentences=[f"{body.name}: {body.value}"])
    f = DraftFact(
        category=body.category,
        name=body.name if body.category == "menu" else body.name.casefold(),
        display_value=body.value,
        standard_value=body.standard(),
        changed_by=sheet.actor,
        origin="edited" if fid else "added",
        citations=[f"[{source.doc_id}:0]"],
    )
    if fid:
        f.id = fid

    if any(identity(item) == identity(f) and item.id != fid for item in sheet.facts.values()):
        raise Stale("This fact is already in the draft.")
    await source_row(sheet.conn, sheet.bid, source)
    await sheet.put(f)
    return await sheet.audit("fact.edited" if fid else "fact.added", fact_id=str(f.id))
