from typing import Annotated, ClassVar, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    field_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.agents.base import BaseAgent


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    item: int
    price: int


def parse_pair(value: object, handler: ValidatorFunctionWrapHandler) -> Pair | None:
    try:
        return handler(value)
    except ValidationError:
        return None


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    category: Literal["basics", "hours", "menu", "dietary", "services", "about", "other"]
    name: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=500)
    sentence_ids: list[int] = Field(default_factory=list)
    evidence: list[Annotated[Pair | SkipJsonSchema[None], WrapValidator(parse_pair)]] = Field(
        default_factory=list
    )


def parse_item(value: object, handler: ValidatorFunctionWrapHandler) -> Proposal | None:
    """Keep valid siblings if the provider returns a malformed fact."""
    try:
        return handler(value)
    except ValidationError:
        return None


class Proposals(BaseModel):
    repair_hint: ClassVar[str] = (
        "The previous response had invalid structure. Return a facts array. "
        "Each entry needs category, name and value as strings and sentence_ids "
        "as an array of integers or evidence as item/price index pairs."
    )
    facts: list[Annotated[Proposal | SkipJsonSchema[None], WrapValidator(parse_item)]]

    @field_validator("facts")
    @classmethod
    def require_valid_item(cls, facts: list[Proposal | None]) -> list[Proposal | None]:
        if facts and not any(facts):
            raise ValueError("All entries malformed")
        return facts


class FactExtractor(BaseAgent[Proposals]):
    name = "fact_extractor"
    slots = ("page",)
    output_schema = Proposals
    prompt_version = "4"
