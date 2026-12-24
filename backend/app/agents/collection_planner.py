from typing import Literal

from pydantic import BaseModel, Field

from app.agents.base import BaseAgent


class Decision(BaseModel):
    action: Literal["read_page", "investigate_conflict", "finish"]
    page_id: int | None = Field(default=None, strict=True)
    target_facts: list[str] = Field(default_factory=list)
    reason: str = Field(default="", max_length=300)


class CollectionPlanner(BaseAgent[Decision]):
    name = "collection_planner"
    prompt_version = "1"
    slots = ("state",)
    output_schema = Decision
