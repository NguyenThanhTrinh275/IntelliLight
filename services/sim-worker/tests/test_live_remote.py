"""The remote PolicyClient of Live: concurrent POST /v1/act with a 200 ms deadline (D-020)."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from intellilight_core.api import ACT_PATH, ActRequest
from intellilight_sim_worker.live.remote import RemotePolicy

SIG = "6af438e23b66"


def _request(tls_id: str) -> ActRequest:
    return ActRequest(tls_id=tls_id, state=[0.0] * 13, signature=SIG, sim_time=600)


def _remote(handler) -> RemotePolicy:
    return RemotePolicy("http://policy", transport=httpx.MockTransport(handler))


def _answer(action: str = "NEXT") -> httpx.Response:
    return httpx.Response(200, json={"action": action, "source": "model", "prob": 0.95,
                                     "model_version": "v1"})  # fmt: skip


def test_answers_in_time_are_parsed() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == ACT_PATH
        seen.append(json.loads(request.content))
        return _answer()

    answers = _remote(handler).ask({"A": _request("A")})
    assert seen == [{"tls_id": "A", "state": [0.0] * 13, "signature": SIG, "sim_time": 600}]
    answer = answers["A"]
    assert answer.ok and answer.response.action == "NEXT" and answer.error is None
    assert 0 <= answer.latency_s < 0.2


def test_late_refused_and_unreachable_answers_are_misses() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        tls_id = json.loads(request.content)["tls_id"]
        if tls_id == "slow":
            time.sleep(0.4)
            return _answer()
        if tls_id == "refused":
            return httpx.Response(409, json={"error": "signature_mismatch", "detail": "x"})
        if tls_id == "broken":
            return httpx.Response(200, json={"action": "NATIVE", "source": "model", "prob": 1.0,
                                             "model_version": "v1"})  # fmt: skip
        raise httpx.ConnectError("connection refused", request=request)

    start = time.perf_counter()
    answers = _remote(handler).ask({k: _request(k) for k in ("slow", "refused", "broken", "down")})
    assert time.perf_counter() - start < 0.35  # the deadline, not the slow answer
    assert {k: a.ok for k, a in answers.items()} == dict.fromkeys(answers, False)
    assert answers["slow"].error == "timeout" and answers["slow"].latency_s == pytest.approx(0.2)
    assert answers["refused"].error == "http 409"
    assert answers["broken"].error == "invalid answer"
    assert answers["down"].error == "ConnectError"


def test_requests_of_one_grid_point_go_out_together() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        time.sleep(0.1)
        return _answer()

    lights = {f"L{i}": _request(f"L{i}") for i in range(48)}
    start = time.perf_counter()
    answers = _remote(handler).ask(lights)
    assert time.perf_counter() - start < 0.2
    assert all(a.ok for a in answers.values())


def test_nothing_to_ask() -> None:
    assert _remote(lambda r: _answer()).ask({}) == {}


def test_warm_up_repeats_until_a_whole_burst_is_in_time() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 3:  # the first burst is cold: connections, first requests
            time.sleep(0.3)
        return _answer()

    remote = _remote(handler)
    assert remote.warm_up({k: _request(k) for k in ("A", "B", "C")}) == 2  # bursts sent
    assert remote.warm_up({"A": _request("A")}, attempts=1) == 1


def test_warm_up_gives_up_when_the_service_is_down() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    assert _remote(handler).warm_up({"A": _request("A")}, attempts=5) == 5
