from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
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
    facts: list[Annotated[Proposal | SkipJsonSchema[None], WrapValidator(parse_item)]]


class FactExtractor(BaseAgent[Proposals]):
    name = "fact_extractor"
    slots = ("page",)
    output_schema = Proposals
    prompt_version = "2"
