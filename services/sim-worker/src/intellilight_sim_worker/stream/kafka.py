"""Bronze rows to Kafka events (architecture: Đường giám sát streaming, Topic; D-033).

An event is the bronze row plus event_time (= sim_time) and replayed, keyed by tls_id or edge_id
(intellilight_core.stream). Sending never stops the simulation: a full local queue waits for
deliveries once, then a failure is counted and logged, as live_state does with Postgres. The
Live Simulator sends lane_obs and signal_decision; probe comes from the Replay Producer only
(D-047).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from intellilight_core.stream import encode_event, event_rows

log = logging.getLogger(__name__)

BOOTSTRAP_ENV = "KAFKA_BOOTSTRAP"
_PRODUCER_CONFIG = {
    "linger.ms": 50,
    "compression.type": "lz4",
    "queue.buffering.max.messages": 1_000_000,
    "message.timeout.ms": 30_000,
}


class EventSink(Protocol):
    def send(self, topic: str, rows: Iterable[Mapping[str, Any]], replayed: bool = False,
             region: int | None = None) -> int: ...  # fmt: skip
    def flush(self) -> None: ...


class MemoryEvents:
    """Events kept in a list (tests)."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    def send(self, topic: str, rows: Iterable[Mapping[str, Any]], replayed: bool = False,
             region: int | None = None) -> int:  # fmt: skip
        before = len(self.events)
        self.events += [(topic, k, e) for k, e in event_rows(topic, rows, replayed, region)]
        return len(self.events) - before

    def flush(self) -> None:
        pass

    def of(self, topic: str) -> list[dict[str, Any]]:
        return [e for t, _, e in self.events if t == topic]


class KafkaEvents:
    def __init__(self, bootstrap: str = "", producer: Any = None) -> None:
        if producer is None:
            from confluent_kafka import Producer

            producer = Producer({"bootstrap.servers": bootstrap, **_PRODUCER_CONFIG})
        self.producer = producer
        self.failures = 0

    def _fail(self, error: object) -> None:
        self.failures += 1
        if self.failures == 1 or self.failures % 1000 == 0:
            log.warning("event not sent (%d failures): %s", self.failures, error)

    def _delivered(self, error: object, _message: object) -> None:
        if error is not None:
            self._fail(error)

    def _produce(self, topic: str, key: str, value: bytes) -> None:
        try:
            self.producer.produce(topic, value=value, key=key.encode(), on_delivery=self._delivered)
        except BufferError:  # the local queue is full: wait for deliveries once
            self.producer.poll(1.0)
            self.producer.produce(topic, value=value, key=key.encode(), on_delivery=self._delivered)

    def send(self, topic: str, rows: Iterable[Mapping[str, Any]], replayed: bool = False,
             region: int | None = None) -> int:  # fmt: skip
        sent = 0
        for key, event in event_rows(topic, rows, replayed, region):
            try:
                self._produce(topic, key, encode_event(event))
                sent += 1
            except Exception as exc:  # noqa: BLE001 - the simulation goes on without Kafka
                self._fail(exc)
        self.producer.poll(0)
        return sent

    def flush(self) -> None:
        left = self.producer.flush(10.0)
        if left:
            self._fail(f"{left} events still queued after 10 s")


def kafka_events_from_env() -> KafkaEvents | None:
    bootstrap = os.environ.get(BOOTSTRAP_ENV)
    return KafkaEvents(bootstrap) if bootstrap else None
