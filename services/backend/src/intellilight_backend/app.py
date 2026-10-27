"""The Backend API of the web (architecture: Thành phần, Ghi đè về native; D-031, D-046).

Reads: generations and their exam from the web tables (`sync`), the generation workflows from
Argo, the map from static/<map>/net.xml, the state of the Live lights (live_state) with the
congestion of the last windows and the alerts of the streaming monitor, pushed over the WebSocket
/ws/live every push_every_s. Changes need HTTP basic auth with the password of a
Secret (D-031): run a generation, put a light back on its native program for some minutes or
lift that, and change the replicas of the Policy Service for the fault demo. An override only
ever goes back to native: no one sends a light an arbitrary command. Without a password every
change is refused.

Every auto_every_s the Backend turns each new jam alert of Spark Streaming into an override of
exactly the alert's tls_id for auto_override_sim_s simulated seconds (until_sim_time, D-026): an
alert from replayed events names a prefixed light and never touches a live one (D-033).
"""

# No `from __future__ import annotations`: FastAPI must see the Depends of the closures below
import asyncio
import secrets
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, Field, field_validator

from intellilight_core.config import CONFIG
from intellilight_core.storage import LakeLayout, join, read_bytes

from .geo import map_geometry
from .kube import Kube

NET_FILE = "net.xml"  # static/<map>/net.xml (architecture: Bố cục bucket)
MAX_REPLICAS = 8  # the HPA of the Policy Service (architecture: Policy Service)


class Store(Protocol):
    def generations(self) -> list[dict[str, Any]]: ...
    def generation(self, generation: int) -> dict[str, Any] | None: ...
    def live_state(self) -> list[dict[str, Any]]: ...
    def overrides(self) -> list[dict[str, Any]]: ...
    def add_override(self, tls_id: str, reason: str, until: datetime | None,
                     until_sim_time: int | None) -> dict[str, Any]: ...  # fmt: skip
    def remove_override(self, tls_id: str) -> int: ...
    def congestion(self) -> list[dict[str, Any]]: ...
    def alerts(self) -> list[dict[str, Any]]: ...
    def apply_alerts(self, override_sim_s: int, window_s: int) -> list[dict[str, Any]]: ...


class RunGeneration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    generation: int = Field(ge=0)
    collect_runs: int = Field(default=12, ge=1, le=100)


class NewOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tls_id: str = Field(min_length=1)
    reason: str
    minutes: int = Field(ge=1, le=24 * 60)

    @field_validator("reason")
    @classmethod
    def _said(cls, reason: str) -> str:
        if not reason.strip():
            raise ValueError("an override needs a reason")
        return reason.strip()


class Replicas(BaseModel):
    model_config = ConfigDict(extra="forbid")
    replicas: int = Field(ge=0, le=MAX_REPLICAS)


def create_app(
    store: Store,
    kube: Kube | None,
    lake: LakeLayout,
    map_id: str,
    password: str | None,
    user: str = "admin",
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    push_every_s: float = 2.0,
    auto_every_s: float = 2.0,
) -> FastAPI:
    async def auto_overrides() -> None:
        while True:
            try:
                await asyncio.to_thread(store.apply_alerts, CONFIG.auto_override_sim_s,
                                        CONFIG.congestion_window_s)  # fmt: skip
            except Exception as exc:  # noqa: BLE001 - Postgres may be restarting; try again
                print(f"automatic overrides failed: {exc}", flush=True)
            await asyncio.sleep(auto_every_s)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(auto_overrides())
        yield
        task.cancel()

    app = FastAPI(title="IntelliLight Backend", lifespan=lifespan)
    basic = HTTPBasic(auto_error=False)
    geometry: dict[str, Any] = {}

    def operator(creds: Annotated[HTTPBasicCredentials | None, Depends(basic)]) -> str:
        if password is None:
            raise HTTPException(503, "changes are off: the Backend has no password")
        if creds is None or not (secrets.compare_digest(creds.username, user)
                                 and secrets.compare_digest(creds.password, password)):  # fmt: skip
            raise HTTPException(401, "wrong user or password",
                                headers={"WWW-Authenticate": "Basic"})  # fmt: skip
        return creds.username

    def cluster() -> Kube:
        if kube is None:
            raise HTTPException(503, "no Kubernetes API in this Backend")
        return kube

    def live() -> dict[str, Any]:
        return jsonable_encoder({"lights": store.live_state(), "overrides": store.overrides(),
                                 "congestion": store.congestion(), "alerts": store.alerts(),
                                 "at": clock()})  # fmt: skip

    @app.get("/api/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/generations")
    def generations() -> list[dict[str, Any]]:
        return store.generations()

    @app.get("/api/generations/{generation}")
    def generation(generation: int) -> dict[str, Any]:
        found = store.generation(generation)
        if found is None:
            raise HTTPException(404, f"generation {generation} is not synced")
        return found

    @app.post("/api/generations", status_code=201)
    def run_generation(body: RunGeneration, _: Annotated[str, Depends(operator)]) -> dict[str, str]:
        return {"workflow": cluster().submit_generation(body.generation, map_id,
                                                        body.collect_runs)}  # fmt: skip

    @app.get("/api/workflows")
    def workflows() -> list[dict[str, Any]]:
        return cluster().workflows()

    @app.get("/api/map")
    def network_map() -> dict[str, Any]:
        if not geometry:
            geometry.update(map_geometry(read_bytes(join(lake.static_dir(map_id), NET_FILE))))
        return geometry

    @app.get("/api/live")
    def live_now() -> dict[str, Any]:
        return live()

    @app.websocket("/ws/live")
    async def live_feed(ws: WebSocket) -> None:
        await ws.accept()
        try:
            while True:
                await ws.send_json(await asyncio.to_thread(live))
                await asyncio.sleep(push_every_s)
        except WebSocketDisconnect:
            return

    @app.get("/api/overrides")
    def overrides() -> list[dict[str, Any]]:
        return store.overrides()

    @app.post("/api/overrides", status_code=201)
    def add_override(body: NewOverride, _: Annotated[str, Depends(operator)]) -> dict[str, Any]:
        until = clock() + timedelta(minutes=body.minutes)
        return store.add_override(body.tls_id, body.reason, until, None)

    @app.delete("/api/overrides/{tls_id}")
    def remove_override(tls_id: str, _: Annotated[str, Depends(operator)]) -> dict[str, int]:
        return {"removed": store.remove_override(tls_id)}

    @app.get("/api/serving")
    def serving() -> dict[str, int]:
        return {"replicas": cluster().policy_replicas()}

    @app.post("/api/serving")
    def scale(body: Replicas, _: Annotated[str, Depends(operator)]) -> dict[str, int]:
        return {"replicas": cluster().scale_policy(body.replicas)}

    return app
