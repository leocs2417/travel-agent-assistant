"""Task-scoped model calls. The OpenAI transport is created only on opt-in."""

import asyncio
import json
import logging
import math
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from time import monotonic
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
import openai
from openai.types.chat import ChatCompletionMessageParam
from pydantic import BaseModel, ValidationError

from app.tool_resources import (
    AdapterError,
    ErrorCode,
    UsageLedger,
    backoff,
    remaining,
    silence_sdk_payload_logs,
)
from app.tool_settings import ToolSettings

log = logging.getLogger(__name__)
RECOVERABLE = {
    ErrorCode.MODEL_NETWORK_ERROR,
    ErrorCode.MODEL_TIMEOUT,
    ErrorCode.MODEL_RATE_LIMITED,
}


@dataclass(frozen=True)
class TokenUsage:
    input: int
    output: int
    total: int


@dataclass(frozen=True)
class ModelReply:
    text: str | None
    usage: TokenUsage | None = None


@dataclass(frozen=True)
class ModelAttempt:
    model: str
    elapsed_seconds: float
    success: bool
    error: ErrorCode | None
    usage: TokenUsage | None
    reserved_tokens: int


class ModelTransport(Protocol):
    async def complete(
        self,
        model: str,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        output_tokens: int,
    ) -> ModelReply: ...


class OpenAITransport:
    def __init__(self, client: openai.AsyncOpenAI) -> None:
        self.client = client.with_options(max_retries=0)

    @classmethod
    def from_settings(
        cls,
        config: ToolSettings,
        before_send: Callable[[httpx.Request], Awaitable[None]] | None = None,
    ) -> "OpenAITransport":
        if (
            not config.real_llm_enabled
            or not config.llm_api_key
            or not config.llm_base_url
        ):
            raise ValueError("Real model transport is disabled")
        url = urlsplit(config.llm_base_url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
        ):
            raise ValueError("Model endpoint must be a credential-free HTTPS URL")
        silence_sdk_payload_logs("openai", "httpx", "httpcore")
        return cls(
            openai.AsyncOpenAI(
                api_key=config.llm_api_key.get_secret_value(),
                base_url=config.llm_base_url,
                max_retries=0,
                http_client=httpx.AsyncClient(
                    follow_redirects=False,
                    trust_env=False,
                    event_hooks={"request": [before_send]} if before_send else None,
                ),
            )
        )

    async def aclose(self) -> None:
        await self.client.close()

    async def complete(
        self,
        model: str,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        output_tokens: int,
    ) -> ModelReply:
        try:
            response = await self.client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=output_tokens,
                response_format=(
                    {
                        "type": "json_schema",
                        "json_schema": {"name": "result", "schema": schema},
                    }
                    if schema is not None
                    else openai.omit
                ),
            )
        except openai.APITimeoutError:
            raise AdapterError(ErrorCode.MODEL_TIMEOUT) from None
        except openai.APIConnectionError:
            raise AdapterError(ErrorCode.MODEL_NETWORK_ERROR) from None
        except openai.APIStatusError as error:
            code = ErrorCode.MODEL_INVALID_RESPONSE
            if error.status_code in (401, 403):
                code = ErrorCode.MODEL_AUTH_ERROR
            elif error.status_code == 402 or error.code == "insufficient_quota":
                code = ErrorCode.MODEL_QUOTA_EXCEEDED
            elif error.status_code == 429:
                code = ErrorCode.MODEL_RATE_LIMITED
            elif error.status_code in (408, 504):
                code = ErrorCode.MODEL_TIMEOUT
            elif error.status_code in (502, 503):
                code = ErrorCode.MODEL_NETWORK_ERROR
            elif 400 <= error.status_code < 500:
                code = ErrorCode.MODEL_INVALID_REQUEST
            raise AdapterError(code) from None
        except (openai.APIError, ValidationError, ValueError, TypeError):
            raise AdapterError(ErrorCode.MODEL_INVALID_RESPONSE) from None

        usage = response.usage
        measured = (
            TokenUsage(usage.prompt_tokens, usage.completion_tokens, usage.total_tokens)
            if usage is not None
            and min(usage.prompt_tokens, usage.completion_tokens, usage.total_tokens)
            >= 0
            else None
        )
        choice = response.choices[0] if response.choices else None
        text = choice.message.content if choice is not None else None
        if choice is not None and (
            choice.finish_reason != "stop" or choice.message.refusal
        ):
            text = None
        return ModelReply(text, measured)


@dataclass(frozen=True)
class ModelLimits:
    calls: int
    tokens: int
    output_tokens: int
    input_reserve: int
    timeout: float
    retries: int = 1
    format_repairs: int = 1

    def __post_init__(self) -> None:
        if (
            min(
                self.calls,
                self.tokens,
                self.output_tokens,
                self.input_reserve,
                self.timeout,
            )
            <= 0
            or self.retries not in (0, 1)
            or not 0 <= self.format_repairs <= 2
        ):
            raise ValueError("Invalid model limits")


@dataclass
class ModelTask:
    user_id: str
    deadline: float
    limits: ModelLimits
    attempts: list[ModelAttempt] = field(default_factory=list)
    calls: int = 0
    charged_tokens: int = 0
    format_repairs: int = 0

    def __post_init__(self) -> None:
        if not self.user_id or not math.isfinite(self.deadline):
            raise ValueError("Model task requires an owner and finite deadline")

    def reserve(self, ledger: UsageLedger, tokens: int) -> None:
        if (
            self.calls >= self.limits.calls
            or self.charged_tokens + tokens > self.limits.tokens
        ):
            raise AdapterError(ErrorCode.MODEL_BUDGET_EXCEEDED)
        ledger.reserve(self.user_id)
        self.calls += 1
        self.charged_tokens += tokens


class ModelClient:
    def __init__(
        self,
        model: str,
        transport: ModelTransport,
        ledger: UsageLedger,
        *,
        native_schema: bool,
    ) -> None:
        self.model = model
        self.transport = transport
        self.ledger = ledger
        self.native_schema = native_schema

    @classmethod
    def real(
        cls,
        settings: ToolSettings,
        before_send: Callable[[httpx.Request], Awaitable[None]] | None = None,
    ) -> tuple["ModelClient", ModelLimits, OpenAITransport]:
        if not settings.real_llm_enabled:
            raise ValueError("Real model transport is disabled")
        assert (
            settings.llm_model and settings.llm_task_calls and settings.llm_task_tokens
        )
        assert settings.llm_max_output_tokens and settings.llm_input_reserve_tokens
        assert settings.llm_timeout_seconds
        limits = ModelLimits(
            settings.llm_task_calls,
            settings.llm_task_tokens,
            settings.llm_max_output_tokens,
            settings.llm_input_reserve_tokens,
            settings.llm_timeout_seconds,
            settings.llm_retries,
            settings.llm_format_repairs,
        )
        ledger = UsageLedger(settings.llm_limits(), ErrorCode.MODEL_BUDGET_EXCEEDED)
        transport = OpenAITransport.from_settings(settings, before_send)
        return (
            cls(
                settings.llm_model,
                transport,
                ledger,
                native_schema=settings.use_native_schema,
            ),
            limits,
            transport,
        )

    async def text(
        self,
        task: ModelTask,
        messages: Sequence[ChatCompletionMessageParam],
    ) -> str:
        reply = await self._request(task, messages, None)
        if not reply.text or not reply.text.strip():
            raise AdapterError(ErrorCode.MODEL_INVALID_RESPONSE)
        return reply.text

    async def structured[T: BaseModel](
        self,
        task: ModelTask,
        messages: Sequence[ChatCompletionMessageParam],
        schema: type[T],
    ) -> T:
        output_schema = schema.model_json_schema()
        native = output_schema if self.native_schema else None
        prompt = list(messages)
        if native is None:
            prompt.insert(
                0,
                {
                    "role": "system",
                    "content": (
                        "Return only JSON matching this schema:\n"
                        + json.dumps(output_schema, ensure_ascii=False)
                    ),
                },
            )
        while True:
            reply = await self._request(task, prompt, native)
            try:
                return schema.model_validate_json(reply.text or "", strict=True)
            except ValidationError:
                log.info(
                    "model format validation failed", extra={"model_name": self.model}
                )
                if task.format_repairs >= task.limits.format_repairs:
                    raise AdapterError(ErrorCode.MODEL_FORMAT_ERROR) from None
                task.format_repairs += 1
                prompt.append(
                    {
                        "role": "user",
                        "content": (
                            "The prior response did not match the schema. "
                            "Produce a corrected JSON response only."
                        ),
                    }
                )

    async def _request(
        self,
        task: ModelTask,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
    ) -> ModelReply:
        # Reserve conservative serialized-input sizing plus configured provider overhead
        # and an output cap. The provider's actual tokenizer/overhead is unverified.
        input_bytes = len(json.dumps([messages, schema], ensure_ascii=False).encode())
        reserved = input_bytes + task.limits.input_reserve + task.limits.output_tokens
        for retry in range(task.limits.retries + 1):
            timeout = min(
                task.limits.timeout, remaining(task.deadline, ErrorCode.MODEL_TIMEOUT)
            )
            task.reserve(self.ledger, reserved)
            started = monotonic()
            error: ErrorCode | None = None
            usage: TokenUsage | None = None
            succeeded = False
            try:
                async with asyncio.timeout(timeout):
                    reply = await self.transport.complete(
                        self.model, messages, schema, task.limits.output_tokens
                    )
                usage = reply.usage
                if usage is not None:
                    task.charged_tokens += usage.total - reserved
                    if task.charged_tokens > task.limits.tokens:
                        raise AdapterError(ErrorCode.MODEL_BUDGET_EXCEEDED)
                succeeded = True
                return reply
            except TimeoutError:
                error = ErrorCode.MODEL_TIMEOUT
            except AdapterError as exc:
                error = exc.code
            except asyncio.CancelledError:
                log.info("model call cancelled", extra={"model_name": self.model})
                raise
            finally:
                attempt = ModelAttempt(
                    self.model, monotonic() - started, succeeded, error, usage, reserved
                )
                task.attempts.append(attempt)
                log.info(
                    "model call",
                    extra={
                        "model_name": self.model,
                        "attempt_count": task.calls,
                        "elapsed_seconds": attempt.elapsed_seconds,
                        "success": attempt.success,
                        "error_category": error,
                        "token_usage": usage,
                    },
                )
            assert error is not None
            if error not in RECOVERABLE or retry == task.limits.retries:
                raise AdapterError(error) from None
            await backoff(task.deadline, 0.05, ErrorCode.MODEL_TIMEOUT)
        raise AssertionError("unreachable")
