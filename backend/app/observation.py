"""Task-local, payload-free diagnostics. Pilot summaries survive process exit."""

import json
import logging
import os
from collections import Counter
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
from typing import Literal

import httpx

log = logging.getLogger(__name__)
graph_node: ContextVar[str | None] = ContextVar("graph_node", default=None)


@dataclass
class Observation:
    task_id: str
    started: float = field(default_factory=monotonic)
    events: list[dict[str, object]] = field(default_factory=list)
    counts: Counter[str] = field(default_factory=Counter)
    nodes: dict[str, float] = field(default_factory=dict)

    def finish(
        self,
        status: str,
        failure: str | None,
        pilot: dict[str, object] | None,
        directory: Path | None,
    ) -> None:
        summary = {
            "task_id": self.task_id,
            "status": status,
            "failure": failure,
            "elapsed_seconds": monotonic() - self.started,
            "counts": dict(self.counts),
            "events": self.events,
            "pilot": pilot,
        }
        log.info("task diagnostics %s", json.dumps(summary, ensure_ascii=False))
        if failure == "MODEL_BUDGET_EXCEEDED":
            log.warning(
                "model budget exhausted: task_id=%s attempts_by_node=%s counts=%s",
                self.task_id,
                dict(
                    Counter(
                        str(event.get("graph_node"))
                        for event in self.events
                        if event.get("kind") == "llm_attempt"
                    )
                ),
                dict(self.counts),
            )
        if directory is None:
            return
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=directory,
                prefix=".pilot-summary-",
                delete=False,
            ) as output:
                temporary = Path(output.name)
                json.dump(summary, output, ensure_ascii=False)
                output.flush()
                os.fsync(output.fileno())
            temporary.replace(directory / f"task-{self.task_id}.json")
        except OSError:
            log.error("pilot summary write failed for task %s", self.task_id)
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)


current: ContextVar[Observation | None] = ContextVar("observation", default=None)


def record(kind: str, **fields: object) -> None:
    if obs := current.get():
        obs.events.append({"kind": kind, "graph_node": graph_node.get(), **fields})


def count(key: str, by: int = 1) -> None:
    if obs := current.get():
        obs.counts[key] += by


def node_event(name: str, status: str, **fields: object) -> None:
    if obs := current.get():
        now = monotonic()
        if status == "started":
            obs.nodes[name] = now
        else:
            start = obs.nodes.pop(name, now)
            record(
                "node", node=name, status=status, elapsed_seconds=now - start, **fields
            )


async def llm_http_status(response: httpx.Response) -> None:
    http_status("llm", response)


async def mcp_http_status(response: httpx.Response) -> None:
    http_status("mcp", response)


def http_status(service: Literal["llm", "mcp"], response: httpx.Response) -> None:
    count(f"{service}_http_responses")
    if response.is_error:
        count(f"{service}_http_error_status")
    started = response.request.extensions.get("pilot_wire_started")
    if isinstance(started, float):
        record(
            "http_response_headers",
            service=service,
            status=response.status_code,
            operation=response.request.extensions.get("pilot_wire_operation"),
            elapsed_seconds=monotonic() - started,
        )
