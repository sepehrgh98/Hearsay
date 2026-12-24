"""LLM client for local models served by Ollama (free, runs on this machine)."""

import logging
import time
from collections.abc import Sequence
from typing import Any
from uuid import uuid4

import httpx
import ollama
from ollama import AsyncClient, ChatResponse
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.llm.base import (
    LLMClient,
    LLMError,
    LLMOutputError,
    LLMResponse,
    LLMTransientError,
    ModelTier,
    Usage,
    log_usage,
)
from app.llm.context import llm_call_context
from app.llm.tool_calls import (
    AssistantMessage,
    ToolCall,
    ToolDefinition,
    ToolMessage,
    ToolResultMessage,
    UserMessage,
)

logger = logging.getLogger(__name__)


class OllamaClient(LLMClient):
    """Calls a model on a local Ollama server.

    Structured output: Ollama's `format` parameter takes the JSON schema and constrains the
    model's answer to it. We still validate with Pydantic and retry once if it fails.

    Retries: a local server has no rate limits, so there is no backoff. If Ollama is not
    running, the call fails at once with a clear message.
    """

    def __init__(self, settings: Settings, sdk: AsyncClient | None = None) -> None:
        self._sdk = sdk or AsyncClient(
            host=settings.ollama_host, timeout=settings.llm_timeout_seconds
        )
        self._host = settings.ollama_host
        self._options: dict[str, int | float] = {
            "num_ctx": settings.ollama_num_ctx,
            "num_predict": settings.llm_max_tokens,
        }
        if settings.ollama_temperature is not None:
            self._options["temperature"] = settings.ollama_temperature
        if settings.ollama_seed is not None:
            self._options["seed"] = settings.ollama_seed
        self._think = settings.ollama_think
        self._models: dict[ModelTier, str] = {
            "fast": settings.ollama_fast_model,
            "strong": settings.ollama_strong_model,
        }

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        tier: ModelTier = "fast",
    ) -> LLMResponse[str]:
        model = self._models[tier]
        response, latency_ms = await self._call(model, prompt, system, json_schema=None)
        usage = _usage(model, [response], latency_ms)
        log_usage(logger, usage)
        return LLMResponse(content=response.message.content or "", usage=usage)

    async def generate_structured[S: BaseModel](
        self,
        prompt: str,
        schema: type[S],
        *,
        system: str | None = None,
        tier: ModelTier = "fast",
    ) -> LLMResponse[S]:
        model = self._models[tier]
        json_schema = schema.model_json_schema()
        responses: list[ChatResponse] = []
        total_latency_ms = 0.0

        for attempt in (1, 2):  # one retry if the answer does not fit the schema
            response, latency_ms = await self._call(model, prompt, system, json_schema)
            responses.append(response)
            total_latency_ms += latency_ms
            try:
                content = schema.model_validate_json(response.message.content or "")
            except ValidationError:
                logger.warning("Invalid %s output on attempt %d", schema.__name__, attempt)
                if attempt == 1 and (hint := getattr(schema, "repair_hint", None)):
                    prompt += "\n" + hint
                continue
            usage = _usage(model, responses, total_latency_ms)
            log_usage(logger, usage)
            return LLMResponse(content=content, usage=usage)

        log_usage(logger, _usage(model, responses, total_latency_ms))
        raise LLMOutputError(f"{model}'s answer did not match {schema.__name__} after 2 attempts")

    async def generate_with_tools(
        self,
        messages: Sequence[ToolMessage],
        tools: Sequence[ToolDefinition],
        *,
        system: str | None = None,
        tier: ModelTier = "fast",
    ) -> LLMResponse[AssistantMessage]:
        model = self._models[tier]
        turns = [{"role": "system", "content": system}] if system else []
        turns.extend(_tool_messages(messages))
        response, latency_ms = await self._request(
            model,
            turns,
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in tools
            ],
        )
        usage = _usage(model, [response], latency_ms)
        log_usage(logger, usage)
        _check_stop(model, response)
        try:
            calls = [
                ToolCall.model_validate(
                    {
                        "id": uuid4().hex,
                        "name": item.function.name,
                        "arguments": item.function.arguments,
                    }
                )
                for item in response.message.tool_calls or []
            ]
            answer = AssistantMessage(text=response.message.content or "", tool_calls=calls)
        except ValidationError as exc:
            raise LLMOutputError(f"{model} returned an invalid tool-calling reply.") from exc
        return LLMResponse(content=answer, usage=usage)

    async def _call(
        self,
        model: str,
        prompt: str,
        system: str | None,
        json_schema: dict[str, Any] | None,
    ) -> tuple[ChatResponse, float]:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        response, latency_ms = await self._request(model, messages, json_schema=json_schema)
        _check_stop(model, response)
        return response, latency_ms

    async def _request(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        json_schema: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[ChatResponse, float]:
        start = time.perf_counter()
        options = self._options
        if limit := llm_call_context.get().output_limit:
            options = {**options, "num_predict": min(limit, options["num_predict"])}
        try:
            response = await self._sdk.chat(
                model=model,
                messages=messages,
                format=json_schema,
                options=options,
                think=self._think,
                tools=tools,
            )
        except ValidationError as exc:
            raise LLMOutputError(f"{model} returned an invalid response.") from exc
        except ConnectionError as exc:
            raise LLMTransientError(
                f"Ollama is not reachable at {self._host}. Is it running? (start the Ollama app "
                "or run `ollama serve`)"
            ) from exc
        except httpx.TimeoutException as exc:
            raise LLMTransientError(f"Ollama call to {model} timed out") from exc
        except ollama.ResponseError as exc:
            if exc.status_code == 404:
                raise LLMError(
                    f"Model {model} is not downloaded. Run: ollama pull {model}"
                ) from exc
            error = (
                LLMTransientError
                if exc.status_code in (408, 429) or exc.status_code >= 500
                else LLMError
            )
            raise error(f"Ollama error {exc.status_code}: {exc.error}") from exc
        return response, (time.perf_counter() - start) * 1000


def _check_stop(model: str, response: ChatResponse) -> None:
    if response.done_reason == "length":
        raise LLMOutputError(f"{model}'s answer was cut off (raise LLM_MAX_TOKENS)")


def _usage(model: str, responses: list[ChatResponse], latency_ms: float) -> Usage:
    """Add up tokens over all attempts. Local models cost nothing."""
    return Usage(
        model=model,
        input_tokens=sum(r.prompt_eval_count or 0 for r in responses),
        output_tokens=sum(r.eval_count or 0 for r in responses),
        latency_ms=latency_ms,
        cost_usd=0.0,
    )


def _tool_messages(messages: Sequence[ToolMessage]) -> list[dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    for turn in messages:
        if isinstance(turn, UserMessage):
            turns.append({"role": "user", "content": turn.text})
        elif isinstance(turn, ToolResultMessage):
            content = f"Tool error: {turn.text}" if turn.is_error else turn.text
            turns.append({"role": "tool", "tool_name": turn.name, "content": content})
        else:
            message: dict[str, Any] = {"role": "assistant", "content": turn.text}
            if turn.tool_calls:
                message["tool_calls"] = [
                    {"function": {"name": call.name, "arguments": call.arguments}}
                    for call in turn.tool_calls
                ]
            turns.append(message)
    return turns
