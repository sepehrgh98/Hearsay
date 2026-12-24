"""Observe logical model calls while preserving existing usage listeners."""

from asyncio import CancelledError
from collections.abc import AsyncIterator, Awaitable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from time import perf_counter

from pydantic import BaseModel

from app.core.config import Settings
from app.llm.base import LLMClient, LLMResponse, ModelTier, Usage, usage_listener
from app.llm.context import llm_call_context
from app.llm.tool_calls import AssistantMessage, ToolDefinition, ToolMessage
from app.observability.ledger import CallRecord, Ledger, capture_timings


class ObservedClient(LLMClient):
    def __init__(self, client: LLMClient, ledger: Ledger, settings: Settings) -> None:
        self.context_window = settings.ollama_num_ctx
        self._client = client
        self._ledger = ledger
        self._provider = settings.llm_provider
        if self._provider == "ollama":
            self._fast_model, self._strong_model = (
                settings.ollama_fast_model,
                settings.ollama_strong_model,
            )
        else:
            self._fast_model = settings.anthropic_fast_model
            self._strong_model = settings.anthropic_strong_model

    async def _observe[T](
        self, request: Awaitable[LLMResponse[T]], tier: ModelTier
    ) -> LLMResponse[T]:
        context = llm_call_context.get()
        previous = usage_listener.get()
        usage: Usage | None = None
        started = perf_counter()

        def listen(measurement: Usage) -> None:
            nonlocal usage
            usage = measurement
            if previous is not None:
                previous(measurement)

        def record(error_kind: str | None) -> None:
            model = self._fast_model if tier == "fast" else self._strong_model
            self._ledger.record(
                CallRecord(
                    context,
                    self._provider,
                    usage.model if usage else model,
                    tier,
                    usage,
                    usage.latency_ms if usage else (perf_counter() - started) * 1000,
                    error_kind,
                    datetime.now(UTC),
                )
            )

        token = usage_listener.set(listen)
        try:
            result = await request
        except (Exception, CancelledError) as exc:
            record(type(exc).__name__)
            raise
        else:
            usage = result.usage
            record(None)
            return result
        finally:
            usage_listener.reset(token)

    async def generate(
        self, prompt: str, *, system: str | None = None, tier: ModelTier = "fast"
    ) -> LLMResponse[str]:
        return await self._observe(self._client.generate(prompt, system=system, tier=tier), tier)

    async def generate_structured[S: BaseModel](
        self, prompt: str, schema: type[S], *, system: str | None = None, tier: ModelTier = "fast"
    ) -> LLMResponse[S]:
        return await self._observe(
            self._client.generate_structured(prompt, schema, system=system, tier=tier), tier
        )

    async def generate_with_tools(
        self,
        messages: Sequence[ToolMessage],
        tools: Sequence[ToolDefinition],
        *,
        system: str | None = None,
        tier: ModelTier = "fast",
    ) -> LLMResponse[AssistantMessage]:
        return await self._observe(
            self._client.generate_with_tools(messages, tools, system=system, tier=tier), tier
        )


@asynccontextmanager
async def observe_client(
    client: LLMClient, settings: Settings
) -> AsyncIterator[tuple[LLMClient, Ledger | None]]:
    if not settings.database_url:
        yield client, None
        return
    ledger = Ledger(settings.database_url.get_secret_value())
    async with ledger.run():
        with capture_timings(ledger):
            yield ObservedClient(client, ledger, settings), ledger
