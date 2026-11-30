"""Task-scoped model calls. The OpenAI transport is created only on opt-in."""

import asyncio
import json
import logging
import math
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from time import monotonic
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
import openai
from openai.types.chat import ChatCompletion, ChatCompletionMessageParam
from pydantic import BaseModel, ValidationError

from app.observation import count, current, graph_node, llm_http_status, record
from app.tool_resources import (
    AdapterError,
    ErrorCode,
    UsageLedger,
    VendorStatus,
    backoff,
    remaining,
    silence_sdk_payload_logs,
)
from app.tool_settings import ThinkingMode, ToolSettings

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
    reasoning: int | None = None


@dataclass(frozen=True)
class ModelReply:
    text: str | None
    usage: TokenUsage | None = None
    finish_reason: str | None = None
    content_length: int = 0
    format_reason: str | None = None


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


class NativeSchemaRejected(AdapterError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.MODEL_INVALID_REQUEST)


class OpenAITransport:
    def __init__(
        self, client: openai.AsyncOpenAI, *, thinking_mode: ThinkingMode | None = None
    ) -> None:
        self.thinking_mode = thinking_mode
        self.client = client.with_options(max_retries=0)
        host = client.base_url.host
        self.provider = (
            "volcengine_ark" if host.endswith(".volces.com") else "openai-compatible"
        )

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
                    event_hooks={
                        "request": [before_send] if before_send else [],
                        "response": [llm_http_status],
                    },
                ),
            ),
            thinking_mode=config.llm_thinking_mode,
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
                extra_body=(
                    {"thinking": {"type": self.thinking_mode}}
                    if self.thinking_mode is not None
                    else None
                ),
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
        except openai.APIConnectionError as error:
            if isinstance(error.__cause__, AdapterError):
                raise error.__cause__ from None
            raise AdapterError(ErrorCode.MODEL_NETWORK_ERROR) from None
        except openai.APIStatusError as error:
            detail = VendorStatus(
                error.status_code,
                error.code if isinstance(error.code, str) else None,
                error.response.headers.get("x-request-id")
                if error.response is not None
                else None,
            )
            if (
                schema is not None
                and error.status_code in (400, 422)
                and (
                    (
                        isinstance(error.param, str)
                        and error.param.startswith("response_format")
                    )
                    or error.code
                    in {"invalid_json_schema", "json_schema_not_supported"}
                )
            ):
                raise NativeSchemaRejected() from None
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
            raise AdapterError(code, detail) from None
        except (openai.APIError, ValidationError, ValueError, TypeError):
            return ModelReply(None, format_reason="unrecognized_format_error")

        if not isinstance(response, ChatCompletion):
            return ModelReply(None, format_reason="unrecognized_format_error")
        usage = response.usage
        details = getattr(usage, "completion_tokens_details", None)
        reasoning = getattr(details, "reasoning_tokens", None)
        measured = (
            TokenUsage(
                usage.prompt_tokens,
                usage.completion_tokens,
                usage.total_tokens,
                reasoning if isinstance(reasoning, int) and reasoning >= 0 else None,
            )
            if usage is not None
            and all(
                type(value) is int and value >= 0
                for value in (
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    usage.total_tokens,
                )
            )
            else None
        )
        choice = response.choices[0] if response.choices else None
        text = choice.message.content if choice is not None else None
        finish = choice.finish_reason if choice is not None else None
        if choice is not None and (
            choice.message.refusal or finish == "content_filter"
        ):
            reason = "refusal"
        elif finish == "length":
            reason = "truncated"
        elif finish not in (None, "stop"):
            reason = "unrecognized_format_error"
        elif not isinstance(text, str) or not text.strip():
            reason = "empty_response"
        else:
            reason = None
        safe_finish = (
            finish
            if finish
            in {"stop", "length", "content_filter", "tool_calls", "function_call", None}
            else "other"
        )
        return ModelReply(
            text if reason is None else None,
            measured,
            safe_finish,
            len(text) if isinstance(text, str) else 0,
            reason,
        )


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
        grant_wire: Callable[[int], None] | None = None,
    ) -> None:
        self.model = model
        self.transport = transport
        self.ledger = ledger
        self.native_schema = native_schema
        self.grant_wire = grant_wire

    @classmethod
    def real(
        cls,
        settings: ToolSettings,
        before_send: Callable[[httpx.Request], Awaitable[None]] | None = None,
        grant_wire: Callable[[int], None] | None = None,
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
                grant_wire=grant_wire,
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
        *,
        prompt_id: str | None = None,
        prompt_version: str | None = None,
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
        schema_version = sha256(
            json.dumps(output_schema, sort_keys=True).encode()
        ).hexdigest()[:12]
        metadata: dict[str, object] = {
            "provider": (
                self.transport.provider
                if isinstance(self.transport, OpenAITransport)
                else "custom"
            ),
            "prompt_id": prompt_id,
            "prompt_version": prompt_version,
            "schema_name": schema.__name__,
            "schema_version": schema_version,
            "native_schema": native is not None,
        }
        while True:
            try:
                reply = await self._request(task, prompt, native, metadata)
            except NativeSchemaRejected:
                self._format_diagnostic("native_schema_incompatible", metadata)
                raise
            reason = reply.format_reason
            issues: list[dict[str, object]] = []
            if reason is None and not (reply.text or "").strip():
                reason = "empty_response"
            if reason is None:
                try:
                    return schema.model_validate_json(reply.text or "", strict=True)
                except ValidationError as error:
                    errors = error.errors(include_input=False, include_url=False)
                    reason = (
                        "invalid_json"
                        if any(e["type"] == "json_invalid" for e in errors)
                        else "schema_validation"
                    )
                    # Dynamic path components might be user data. Only keep declared
                    # field names and array indexes, never messages or input values.
                    properties = set(schema.model_fields)
                    for definition in output_schema.get("$defs", {}).values():
                        properties.update(definition.get("properties", {}))
                    for item in errors[:12]:
                        issue: dict[str, object] = {
                            "type": item["type"],
                            "path": [
                                part
                                if isinstance(part, int) or part in properties
                                else "<field>"
                                for part in item["loc"]
                            ],
                        }
                        if item["type"] in {
                            "revision_branch_fields",
                            "revision_target_required",
                            "revision_duration_nonzero",
                        }:
                            context = item.get("ctx", {})
                            for key in (
                                "missing_fields",
                                "forbidden_fields",
                                "constraint_fields",
                            ):
                                names = context.get(key)
                                if isinstance(names, list):
                                    issue[key] = [
                                        name
                                        for name in names
                                        if isinstance(name, str) and name in properties
                                    ]
                        issues.append(issue)
            self._format_diagnostic(
                reason,
                {
                    **metadata,
                    "finish_reason": reply.finish_reason,
                    "content_length": reply.content_length or len(reply.text or ""),
                },
                issues,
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

    def _format_diagnostic(
        self,
        reason: str,
        metadata: dict[str, object],
        issues: list[dict[str, object]] | None = None,
    ) -> None:
        fields = {
            "reason": reason,
            "model": self.model,
            "issues": issues or [],
            **metadata,
        }
        count("llm_format_failures")
        record("model_format", **fields)
        obs = current.get()
        log.warning(
            "model format diagnostic %s",
            json.dumps(
                {
                    "task_id": obs.task_id if obs else None,
                    "graph_node": graph_node.get(),
                    **fields,
                }
            ),
        )

    async def _request(
        self,
        task: ModelTask,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        metadata: dict[str, object] | None = None,
    ) -> ModelReply:
        # Reserve conservative serialized-input sizing plus configured provider overhead
        # and an output cap. The provider's actual tokenizer/overhead is unverified.
        input_bytes = len(json.dumps([messages, schema], ensure_ascii=False).encode())
        reserved = input_bytes + task.limits.input_reserve + task.limits.output_tokens
        for retry in range(task.limits.retries + 1):
            timeout = min(
                task.limits.timeout, remaining(task.deadline, ErrorCode.MODEL_TIMEOUT)
            )
            try:
                task.reserve(self.ledger, reserved)
            except AdapterError:
                count("llm_budget_rejected")
                raise
            started = monotonic()
            error: ErrorCode | None = None
            vendor_detail: VendorStatus | None = None
            usage: TokenUsage | None = None
            succeeded = False
            reply: ModelReply | None = None
            before_charge = task.charged_tokens - reserved
            try:
                async with asyncio.timeout(timeout):
                    if self.grant_wire is not None:
                        self.grant_wire(reserved)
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
            except NativeSchemaRejected as exc:
                error = exc.code
                vendor_detail = exc.detail
                raise
            except AdapterError as exc:
                error = exc.code
                vendor_detail = exc.detail
            except asyncio.CancelledError:
                log.info("model call cancelled", extra={"model_name": self.model})
                raise
            finally:
                attempt = ModelAttempt(
                    self.model, monotonic() - started, succeeded, error, usage, reserved
                )
                task.attempts.append(attempt)
                count("llm_application_attempts")
                count("llm_reserved_tokens", reserved)
                count("llm_settled_tokens", task.charged_tokens - before_charge)
                if not succeeded:
                    count("llm_application_failures")
                if usage is None:
                    count("llm_usage_missing")
                else:
                    count("llm_input_tokens", usage.input)
                    count("llm_output_tokens", usage.output)
                    count("llm_total_tokens", usage.total)
                    if usage.reasoning is not None:
                        count("llm_reasoning_tokens", usage.reasoning)
                        count("llm_reasoning_usage_available")
                record(
                    "llm_attempt",
                    model=self.model,
                    attempt=task.calls,
                    elapsed_seconds=attempt.elapsed_seconds,
                    success=succeeded,
                    error=error,
                    usage=asdict(usage) if usage else None,
                    reserved_tokens=reserved,
                    settled_tokens=task.charged_tokens - before_charge,
                    finish_reason=reply.finish_reason if reply else None,
                    content_length=reply.content_length if reply else 0,
                    vendor_status=asdict(vendor_detail) if vendor_detail else None,
                    **(metadata or {}),
                )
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
