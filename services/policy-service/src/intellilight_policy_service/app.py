"""POST /v1/act (architecture: Policy Service; D-010, D-026, D-043).

Each request: check the signature (409) and the state length (422); a light bound native in
bindings.json, or missing from it, gets NATIVE from `binding`; an overridden light gets NATIVE
from `override`; otherwise the model chooses greedily with numpy, and with probability
epsilon_live safe exploration flips to the other action (source `explore`, prob epsilon_live;
the greedy answer has prob 1 - epsilon_live). The Live Simulator asks only at decision points,
past min green and before max green, so a flip is always a valid action. Before the first
promotion no model is loaded and every light gets NATIVE from `binding`.

The service is stateless apart from the model and the overrides snapshot, which background
threads refresh; it never reads Kafka or the data lake beyond models/ (invariant 9).
/openapi.json serves the golden contract exactly; /metrics and /healthz are operational only.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import numpy as np
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.types import ASGIApp, Receive, Scope, Send

from intellilight_core.api import ACT_PATH, ActRequest, ActResponse, ErrorResponse, build_openapi
from intellilight_core.config import CONFIG
from intellilight_core.model import greedy_action, q_values
from intellilight_core.phases import Action

from .models import ModelStore
from .overrides import OverrideCache

# Buckets around the 200 ms deadline of the Live Simulator and the 50 ms goal of E2
LATENCY_BUCKETS = (0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.5, 1.0)


class ApiError(Exception):
    def __init__(self, status: int, error: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.error, self.detail = status, error, detail


def _native(source: str) -> ActResponse:
    return ActResponse(action="NATIVE", source=source, prob=1.0, model_version=None)


class Policy:
    def __init__(
        self,
        store: ModelStore,
        overrides: OverrideCache,
        epsilon: float = CONFIG.epsilon_live,
        rng: np.random.Generator | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not 0 <= epsilon <= 1:
            raise ValueError(f"epsilon_live must be in [0, 1], got {epsilon}")
        self.store = store
        self.overrides = overrides
        self.epsilon = epsilon
        self.rng = rng if rng is not None else np.random.default_rng()
        self.clock = clock
        self._rng_lock = threading.Lock()  # numpy Generators are not thread-safe

    def _explore(self) -> bool:
        if self.epsilon == 0:
            return False
        with self._rng_lock:
            return bool(self.rng.random() < self.epsilon)

    def act(self, request: ActRequest) -> ActResponse:
        served = self.store.served
        if served is None:
            return _native("binding")
        if request.signature != served.signature:
            raise ApiError(409, "signature_mismatch",
                           f"request signature {request.signature}, model {served.version} "
                           f"has {served.signature}")  # fmt: skip
        if len(request.state) != served.weights.input_dim:
            raise ApiError(422, "bad_state_dim",
                           f"state has {len(request.state)} values, model {served.version} "
                           f"expects {served.weights.input_dim}")  # fmt: skip
        if not served.controls(request.tls_id):
            return _native("binding")
        if self.overrides.active(request.tls_id, self.clock(), request.sim_time) is not None:
            return _native("override")
        greedy = greedy_action(q_values(served.weights, np.asarray(request.state, np.float32)))
        if self._explore():
            other = Action.KEEP if greedy is Action.NEXT else Action.NEXT
            return ActResponse(action=other.name, source="explore", prob=self.epsilon,
                               model_version=served.version)  # fmt: skip
        return ActResponse(action=greedy.name, source="model", prob=1.0 - self.epsilon,
                           model_version=served.version)  # fmt: skip


class Metrics:
    def __init__(self, policy: Policy) -> None:
        self.registry = CollectorRegistry()
        self.latency = Histogram("act_latency_seconds", "Time to answer POST /v1/act",
                                 buckets=LATENCY_BUCKETS, registry=self.registry)  # fmt: skip
        self.responses = Counter("act_responses", "Answers by source", ["source"],
                                 registry=self.registry)  # fmt: skip
        self.errors = Counter("act_errors", "Refused requests by error", ["error"],
                              registry=self.registry)  # fmt: skip
        stale = Gauge("overrides_stale_seconds", "Age of the overrides snapshot in use",
                      registry=self.registry)  # fmt: skip
        stale.set_function(lambda: policy.overrides.stale_seconds(policy.clock()))


class TimedAct:
    """Plain ASGI middleware timing POST /v1/act, refusals included; Starlette's
    BaseHTTPMiddleware costs about a millisecond per request."""

    def __init__(self, app: ASGIApp, histogram: Histogram) -> None:
        self.app, self.histogram = app, histogram

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != ACT_PATH:
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        try:
            await self.app(scope, receive, send)
        finally:
            self.histogram.observe(time.perf_counter() - start)


def refresh_forever(policy: Policy, stop: threading.Event) -> list[threading.Thread]:
    """Reload models/current.json every model_reload_s and overrides every overrides_reload_s."""

    def loop(interval: float, step: Callable[[], object]) -> None:
        while not stop.wait(interval):
            step()

    threads = [
        threading.Thread(target=loop, args=(CONFIG.model_reload_s, policy.store.refresh),
                         name="model-reload", daemon=True),
        threading.Thread(target=loop, name="overrides-reload", daemon=True,
                         args=(CONFIG.overrides_reload_s,
                               lambda: policy.overrides.refresh(policy.clock()))),
    ]  # fmt: skip
    for thread in threads:
        thread.start()
    return threads


def create_app(policy: Policy, refresh: bool = False) -> FastAPI:
    """The service; refresh starts the reload threads (off in tests, which refresh by hand)."""

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        stop = threading.Event()
        threads = refresh_forever(policy, stop) if refresh else []
        yield
        stop.set()
        for thread in threads:
            thread.join(timeout=1)

    app = FastAPI(title="IntelliLight Policy Service", lifespan=lifespan)
    app.openapi = build_openapi  # the golden contract, not FastAPI's own rendering
    metrics = Metrics(policy)

    def error(status: int, code: str, detail: str) -> JSONResponse:
        metrics.errors.labels(code).inc()
        body = ErrorResponse(error=code, detail=detail)
        return JSONResponse(body.model_dump(), status_code=status)

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error(exc.status, exc.error, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        detail = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        return error(422, "invalid_request", detail)

    app.add_middleware(TimedAct, histogram=metrics.latency)

    # async and without response re-validation: the Live Simulator sends the requests of one grid
    # point together, up to 48 at once, and the GIL serves them one after another (D-043)
    @app.post(ACT_PATH)
    async def act(request: ActRequest) -> Response:
        answer = policy.act(request)
        metrics.responses.labels(answer.source).inc()
        return Response(answer.model_dump_json(), media_type="application/json")

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict:
        served = policy.store.served
        return {"model_version": None if served is None else served.version,
                "pinned": policy.store.pinned is not None}  # fmt: skip

    @app.get("/metrics", include_in_schema=False)
    def prometheus() -> Response:
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    return app
