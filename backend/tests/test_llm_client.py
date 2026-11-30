import asyncio
import json
from collections.abc import Sequence
from pathlib import Path
from time import monotonic
from typing import Any, Literal

import httpx
import openai
import pytest
from openai.types.chat import ChatCompletionMessageParam
from pydantic import BaseModel, ConfigDict

from app.llm.client import (
    ModelClient,
    ModelLimits,
    ModelReply,
    ModelTask,
    OpenAITransport,
    TokenUsage,
)
from app.observation import Observation, current, graph_node
from app.tool_resources import AdapterError, CumulativeLimits, ErrorCode, UsageLedger
from app.tool_settings import ToolSettings

MESSAGES: list[ChatCompletionMessageParam] = [
    {"role": "user", "content": "Synthetic input"}
]


class Output(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    answer: str


class MockModel:
    def __init__(self, *outcomes: ModelReply | ErrorCode) -> None:
        self.outcomes = list(outcomes)
        self.sent: list[
            tuple[list[ChatCompletionMessageParam], dict[str, Any] | None]
        ] = []

    async def complete(
        self,
        model: str,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        output_tokens: int,
    ) -> ModelReply:
        self.sent.append((list(messages), schema))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, ErrorCode):
            raise AdapterError(outcome)
        return outcome


def create_client(
    fake: MockModel,
    *,
    native: bool = False,
    calls: int = 5,
    repairs: int = 1,
) -> tuple[ModelClient, ModelTask]:
    ledger = UsageLedger(CumulativeLimits(8, 10, 20), ErrorCode.MODEL_BUDGET_EXCEEDED)
    limits = ModelLimits(calls, 20_000, 100, 30, 1, format_repairs=repairs)
    return ModelClient("mock-model", fake, ledger, native_schema=native), ModelTask(
        "user-a", monotonic() + 2, limits
    )


@pytest.mark.asyncio
async def test_model_text_and_missing_usage() -> None:
    client, task = create_client(MockModel(ModelReply("answer")))
    assert await client.text(task, MESSAGES) == "answer"
    assert task.calls == 1 and task.attempts[0].usage is None
    assert task.charged_tokens > 0


@pytest.mark.asyncio
@pytest.mark.parametrize("native", [True, False])
async def test_structured_native_and_prompt_fallback(native: bool) -> None:
    fake = MockModel(ModelReply('{"answer":"ok"}', TokenUsage(10, 5, 15)))
    client, task = create_client(fake, native=native)
    assert (await client.structured(task, MESSAGES, Output)).answer == "ok"
    sent, schema = fake.sent[0]
    assert (schema is not None) == native
    assert (sent[0]["role"] == "system") != native
    assert task.charged_tokens == 15
    assert task.attempts[0].usage == TokenUsage(10, 5, 15)


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["not-json", "{}", '{"answer":123}'])
async def test_format_repair_validation_and_limit(invalid: str) -> None:
    client, task = create_client(
        MockModel(ModelReply(invalid), ModelReply('{"answer":"yes"}'))
    )
    assert (await client.structured(task, MESSAGES, Output)).answer == "yes"
    assert task.calls == 2 and task.format_repairs == 1
    client, task = create_client(MockModel(ModelReply(invalid), ModelReply(invalid)))
    with pytest.raises(AdapterError, match="MODEL_FORMAT_ERROR"):
        await client.structured(task, MESSAGES, Output)
    assert task.calls == 2


@pytest.mark.asyncio
async def test_model_retry_and_budget_share_attempts() -> None:
    client, task = create_client(
        MockModel(ErrorCode.MODEL_NETWORK_ERROR, ModelReply("ok")), calls=2
    )
    assert await client.text(task, MESSAGES) == "ok"
    assert [a.error for a in task.attempts] == [ErrorCode.MODEL_NETWORK_ERROR, None]
    with pytest.raises(AdapterError, match="MODEL_BUDGET_EXCEEDED"):
        await client.text(task, MESSAGES)
    assert task.calls == 2
    client, task = create_client(MockModel(ModelReply("bad")), calls=1)
    with pytest.raises(AdapterError, match="MODEL_BUDGET_EXCEEDED"):
        await client.structured(task, MESSAGES, Output)
    assert task.format_repairs == 1


@pytest.mark.asyncio
async def test_model_nonrecoverable_error() -> None:
    client, task = create_client(MockModel(ErrorCode.MODEL_AUTH_ERROR))
    with pytest.raises(AdapterError, match="MODEL_AUTH_ERROR"):
        await client.text(task, MESSAGES)
    assert task.calls == 1


@pytest.mark.asyncio
async def test_model_deadline_and_cancellation() -> None:
    entered = asyncio.Event()

    class Delayed(MockModel):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            entered.set()
            await asyncio.Future[None]()
            raise AssertionError

    client, task = create_client(Delayed())
    task.deadline = monotonic() + 0.02
    with pytest.raises(AdapterError, match="MODEL_TIMEOUT"):
        await client.text(task, MESSAGES)
    assert task.calls == 1
    entered.clear()
    task.deadline = monotonic() + 1
    pending = asyncio.create_task(client.text(task, MESSAGES))
    await entered.wait()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending


@pytest.mark.asyncio
async def test_openai_sdk_does_not_retry_and_sends_schema() -> None:
    attempts: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(json.loads(request.content))
        if len(attempts) == 1:
            return httpx.Response(503, json={"error": {"message": "synthetic failure"}})
        return httpx.Response(
            200,
            json={
                "id": "mock-1",
                "created": 1,
                "model": "mock-model",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": '{"answer":"mock"}',
                        },
                    }
                ],
            },
        )

    sdk = openai.AsyncOpenAI(
        api_key="synthetic-test-key",
        base_url="https://mock.invalid/v1",
        max_retries=5,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    )
    transport = OpenAITransport(sdk)
    client = ModelClient(
        "mock-model",
        transport,
        UsageLedger(CumulativeLimits(3, 3, 3), ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )
    task = ModelTask("user-a", monotonic() + 2, ModelLimits(2, 10000, 100, 20, 1))
    try:
        assert (await client.structured(task, MESSAGES, Output)).answer == "mock"
        assert task.calls == len(attempts) == 2
        assert attempts[0]["response_format"]["type"] == "json_schema"
        assert attempts[0]["max_tokens"] == 100
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_native_validation_is_strict_and_never_auto_switches_mode() -> None:
    class Count(BaseModel):
        total: int

    fake = MockModel(ModelReply('{"total":"2"}'), ModelReply('{"total":2}'))
    client, task = create_client(fake, native=True)
    assert (await client.structured(task, MESSAGES, Count)).total == 2
    assert task.format_repairs == 1
    assert all(schema is not None for _, schema in fake.sent)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("ok", None),
        ("length", "truncated"),
        ("empty", "empty_response"),
        ("refusal", "refusal"),
        ("json", "invalid_json"),
        ("missing", "schema_validation"),
        ("type", "schema_validation"),
        ("enum", "schema_validation"),
        ("schema", "native_schema_incompatible"),
        ("other", "unrecognized_format_error"),
        ("connection", None),
    ],
)
async def test_transport_diagnostics_are_payload_free(
    case: str, reason: str | None, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    class Review(BaseModel):
        model_config = ConfigDict(strict=True, extra="forbid")
        result: Literal["ok"]
        count: int = 1

    hidden = "private-synthetic-response-marker"
    requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        assert json.loads(request.content)["response_format"]["type"] == "json_schema"
        if case == "connection":
            raise httpx.ConnectError(hidden, request=request)
        if case == "schema":
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": hidden,
                        "param": "response_format.json_schema",
                    }
                },
            )
        text = {
            "json": hidden,
            "missing": "{}",
            "type": '{"result":"ok","count":"wrong"}',
            "enum": json.dumps({"result": hidden}),
            "empty": " ",
        }.get(case, '{"result":"ok"}')
        return httpx.Response(
            200,
            json={
                "id": "mock",
                "created": 1,
                "model": "mock-model",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": {
                            "length": "length",
                            "other": "tool_calls",
                        }.get(case, "stop"),
                        "message": {
                            "role": "assistant",
                            "content": text,
                            "refusal": hidden if case == "refusal" else None,
                        },
                    }
                ],
                **(
                    {
                        "usage": {
                            "prompt_tokens": 10,
                            "completion_tokens": 5,
                            "total_tokens": 15,
                            "completion_tokens_details": {"reasoning_tokens": 2},
                        }
                    }
                    if case in {"ok", "length"}
                    else {}
                ),
            },
        )

    sdk = openai.AsyncOpenAI(
        api_key="synthetic-test-key",
        base_url="https://mock.invalid/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    )
    transport = OpenAITransport(sdk)
    client = ModelClient(
        "mock-model",
        transport,
        UsageLedger(CumulativeLimits(2, 2, 2), ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )
    task = ModelTask(
        "synthetic-user", monotonic() + 4, ModelLimits(1, 10000, 100, 20, 1, 0, 0)
    )
    obs = Observation("test-id")
    token = current.set(obs)
    node = graph_node.set("validate_itinerary")
    try:
        if case == "ok":
            assert (await client.structured(task, MESSAGES, Review)).result == "ok"
            with pytest.raises(AdapterError, match="MODEL_BUDGET_EXCEEDED"):
                await client.structured(task, MESSAGES, Review)
            assert obs.counts["llm_budget_rejected"] == 1
        else:
            expected = {
                "schema": "MODEL_INVALID_REQUEST",
                "connection": "MODEL_NETWORK_ERROR",
            }
            with pytest.raises(
                AdapterError, match=expected.get(case, "MODEL_FORMAT_ERROR")
            ):
                await client.structured(
                    task,
                    MESSAGES,
                    Review,
                    prompt_id="validate",
                    prompt_version="fixture",
                )
    finally:
        current.reset(token)
        graph_node.reset(node)
        await transport.aclose()
    assert requests == obs.counts["llm_application_attempts"] == 1
    assert obs.counts["llm_usage_missing"] == int(case not in {"ok", "length"})
    if case in {"ok", "length"}:
        assert obs.counts["llm_reasoning_tokens"] == 2
        assert obs.counts["llm_settled_tokens"] == 15
    diagnostics = [evt for evt in obs.events if evt["kind"] == "model_format"]
    assert [evt["reason"] for evt in diagnostics] == ([reason] if reason else [])
    if case in {"missing", "type", "enum"}:
        assert diagnostics[0]["issues"] == [
            {
                "type": {
                    "missing": "missing",
                    "type": "int_type",
                    "enum": "literal_error",
                }[case],
                "path": ["count" if case == "type" else "result"],
            }
        ]
    obs.finish(
        "succeeded" if case == "ok" else "failed", reason, {"remaining": {}}, tmp_path
    )
    summary = tmp_path / "task-test-id.json"
    assert hidden not in summary.read_text() + caplog.text
    assert summary.stat().st_mode & 0o777 == 0o600


@pytest.mark.asyncio
async def test_status_error_records_desensitized_vendor_context(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """HTTP status, vendor error code, and request id land in the event;
    the vendor message body never does."""
    hidden = "private-vendor-error-message-marker"

    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            headers={"x-request-id": "req-synthetic-001"},
            json={
                "error": {
                    "code": "InvalidParameter",
                    "message": hidden,
                    "param": "messages",
                    "type": "BadRequest",
                }
            },
        )

    sdk = openai.AsyncOpenAI(
        api_key="synthetic-test-key",
        base_url="https://mock.invalid/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    )
    transport = OpenAITransport(sdk)
    client = ModelClient(
        "mock-model",
        transport,
        UsageLedger(CumulativeLimits(1, 1, 1), ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )
    task = ModelTask("user-a", monotonic() + 2, ModelLimits(1, 10000, 100, 20, 1, 0, 0))
    obs = Observation("test-vendor")
    token = current.set(obs)
    node = graph_node.set("draft_itinerary")
    try:
        with pytest.raises(AdapterError, match="MODEL_INVALID_REQUEST"):
            await client.structured(task, MESSAGES, Output)
    finally:
        current.reset(token)
        graph_node.reset(node)
        await transport.aclose()

    events = [evt for evt in obs.events if evt["kind"] == "llm_attempt"]
    assert len(events) == 1
    assert events[0]["vendor_status"] == {
        "http_status": 400,
        "vendor_code": "InvalidParameter",
        "request_id": "req-synthetic-001",
    }
    text = json.dumps(obs.events, ensure_ascii=False)
    assert hidden not in text
    obs.finish("failed", None, {"remaining": {}}, tmp_path)
    summary = tmp_path / "task-test-vendor.json"
    assert hidden not in summary.read_text() + caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("model_id", "thinking_mode", "native_override", "native"),
    [
        ("doubao-seed-2.0-mini", "disabled", "true", True),
        ("doubao-seed-2.0-mini", "enabled", "false", False),
        ("glm-5.3-flash", None, None, True),
    ],
)
async def test_environment_selected_model_request(
    model_id: str,
    thinking_mode: str | None,
    native_override: str | None,
    native: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key, value in {
        "REAL_LLM_ENABLED": "true",
        "REAL_MCP_ENABLED": "false",
        "LLM_BASE_URL": "https://mock.invalid/api/plan/v3",
        "LLM_API_KEY": "synthetic-only",
        "LLM_MODEL": model_id,
        "LLM_THINKING_MODE": thinking_mode,
        "LLM_NATIVE_SCHEMA_VERIFIED": native_override,
        "LLM_TASK_CALLS": "1",
        "LLM_TASK_TOKENS": "24000",
        "LLM_MAX_OUTPUT_TOKENS": "4096",
        "LLM_INPUT_RESERVE_TOKENS": "8192",
        "LLM_TIMEOUT_SECONDS": "2",
        "LLM_RETRIES": "0",
        "LLM_FORMAT_REPAIRS": "0",
        "LLM_USER_DAILY_CALLS": "1",
        "LLM_SYSTEM_DAILY_CALLS": "1",
        "LLM_SYSTEM_MONTHLY_CALLS": "1",
    }.items():
        if value is None:
            monkeypatch.delenv("TRAVEL_" + key, raising=False)
        else:
            monkeypatch.setenv("TRAVEL_" + key, value)
    settings = ToolSettings(_env_file=None)  # type: ignore[call-arg]
    bodies: list[dict[str, Any]] = []
    reservations: list[int] = []
    sends: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "mock.invalid"
        assert request.url.path == "/api/plan/v3/chat/completions"
        assert request.headers["authorization"] == "Bearer synthetic-only"
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "mock",
                "created": 1,
                "model": model_id,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"answer":"ok"}'},
                    }
                ],
            },
        )

    async def before_send(request: httpx.Request) -> None:
        sends.append(request.method)

    class MockClient(httpx.AsyncClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", MockClient)
    client, limits, transport = ModelClient.real(
        settings, before_send, reservations.append
    )
    task = ModelTask("fixture", monotonic() + 5, limits)
    try:
        assert (await client.structured(task, MESSAGES, Output)).answer == "ok"
    finally:
        await transport.aclose()
    assert sends == ["POST"]
    assert len(bodies) == task.calls == len(reservations) == 1
    assert 4096 + 8192 < reservations[0] <= 24000
    body = bodies[0]
    assert body["model"] == model_id and body["max_tokens"] == 4096
    assert "reasoning_effort" not in body
    assert ("thinking" in body) is (thinking_mode is not None)
    if thinking_mode is not None:
        assert body["thinking"] == {"type": thinking_mode}
    assert ("response_format" in body) is native
    if native:
        assert body["response_format"]["type"] == "json_schema"
        assert (
            body["response_format"]["json_schema"]["schema"]
            == Output.model_json_schema()
        )
        assert body["messages"] == MESSAGES
