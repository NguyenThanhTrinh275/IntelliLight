"""The remote PolicyClient of Live (architecture: Ba bộ phận bên trong worker, Live Simulator).

The requests of one grid point go out together and the simulation waits for them at most
act_timeout_s of real time (D-020): an answer after the deadline, an HTTP error or a malformed
answer is a miss. A request still in flight at the deadline is abandoned; its thread ends with
the client's own timeout.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass

import httpx
from pydantic import ValidationError

from intellilight_core.api import ACT_PATH, ActRequest, ActResponse
from intellilight_core.config import CONFIG


@dataclass(frozen=True)
class Answer:
    response: ActResponse | None  # None: a miss
    latency_s: float  # real time from sending to the answer (the deadline for a timeout)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.response is not None


class RemotePolicy:
    def __init__(
        self,
        url: str,
        timeout_s: float = CONFIG.act_timeout_s,
        max_workers: int = 64,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.timeout_s = timeout_s
        limits = httpx.Limits(max_connections=max_workers, max_keepalive_connections=max_workers)
        self._client = httpx.Client(base_url=url, timeout=timeout_s, limits=limits,
                                    transport=transport)  # fmt: skip
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="act")

    def _post(self, request: ActRequest, sent: float) -> Answer:
        try:
            r = self._client.post(ACT_PATH, json=request.model_dump(mode="json"))
        except httpx.HTTPError as exc:
            return Answer(None, time.perf_counter() - sent, type(exc).__name__)
        latency = time.perf_counter() - sent
        if r.status_code != 200:
            return Answer(None, latency, f"http {r.status_code}")
        try:
            return Answer(ActResponse.model_validate_json(r.content), latency)
        except ValidationError:
            return Answer(None, latency, "invalid answer")

    def ask(self, requests: Mapping[str, ActRequest]) -> dict[str, Answer]:
        """Send every request at once; wait until all are answered or the deadline passes."""
        if not requests:
            return {}
        sent = time.perf_counter()
        futures = {k: self._pool.submit(self._post, r, sent) for k, r in requests.items()}
        wait(futures.values(), timeout=self.timeout_s)
        answers = {}
        for tls_id, future in futures.items():
            answer = future.result() if future.done() else None
            if answer is None or answer.latency_s > self.timeout_s:
                answer = Answer(None, self.timeout_s, "timeout")
            answers[tls_id] = answer
        return answers

    def warm_up(self, requests: Mapping[str, ActRequest], attempts: int = 5) -> int:
        """Send bursts until one is answered in time, at most attempts; return the bursts sent.

        The first burst of a round opens one connection per light while the service may still
        be cold; requests abandoned at the deadline then queue in front of the next bursts, so
        without this the first grid points miss and put lights in FALLBACK (D-043).
        """
        for sent in range(1, attempts + 1):
            if all(answer.ok for answer in self.ask(requests).values()):
                return sent
        return attempts

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._client.close()
