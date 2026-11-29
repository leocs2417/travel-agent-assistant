import asyncio
import json
from collections.abc import Sequence
from time import monotonic
from typing import Any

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
from app.tool_resources import AdapterError, CumulativeLimits, ErrorCode, UsageLedger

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
