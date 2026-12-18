"""Call attribution inherited by parallel graph branches."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Literal, TypedDict, Unpack
from uuid import UUID

type CallSource = Literal["review", "assistant", "quick_check", "mcp", "eval", "business"]


class CallFields(TypedDict, total=False):
    source: CallSource | None
    business_id: UUID | None
    business_job_id: UUID | None
    review_id: UUID | None
    version: int | None
    output_limit: int | None
    agent: str | None


@dataclass(frozen=True)
class CallContext:
    source: CallSource | None = None
    review_id: UUID | None = None
    version: int | None = None
    output_limit: int | None = None
    agent: str | None = None
    business_id: UUID | None = None
    business_job_id: UUID | None = None


_EMPTY_CONTEXT = CallContext()
llm_call_context = ContextVar("llm_call_context", default=_EMPTY_CONTEXT)


@contextmanager
def call_context(**fields: Unpack[CallFields]) -> Iterator[None]:
    token = llm_call_context.set(replace(llm_call_context.get(), **fields))
    try:
        yield
    finally:
        llm_call_context.reset(token)
