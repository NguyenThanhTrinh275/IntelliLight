// Màn Live: the dbp map with every light coloured by who controls it (CLOUD, FALLBACK, override,
// native) and sized by its queue; the overrides, the form that puts a light back on native for
// some minutes, and the fault demo that takes the Policy Service down (architecture: Kịch bản
// demo, bước 4). Live state comes over the WebSocket of the Backend every 2 seconds.
import { useEffect, useMemo, useState } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from "react-leaflet";

import { change, get, liveSocket, type LightState, type Live, type MapGeometry } from "./api";

const COLOURS = {
  cloud: "#16a34a",
  fallback: "#ea580c",
  override: "#7c3aed",
  native: "#6b7280",
} as const;

// CLOUD only when the model drives the light: a connected light whose answer is NATIVE (no model
// yet, or bound native) runs its native program and is shown as native
function category(light: LightState | undefined, overridden: boolean): keyof typeof COLOURS {
  if (overridden || light?.mode === "override") return "override";
  if (!light || light.link === "native") return "native";
  if (light.link === "fallback") return "fallback";
  return light.program === "rl" && light.mode === "model" ? "cloud" : "native";
}

const LEGEND: [keyof typeof COLOURS, string][] = [
  ["cloud", "CLOUD (model điều khiển)"],
  ["fallback", "FALLBACK (mất Policy Service)"],
  ["override", "Ghi đè về native"],
  ["native", "Native (không do model điều khiển)"],
];

export function LivePage() {
  const [geo, setGeo] = useState<MapGeometry | null>(null);
  const [live, setLive] = useState<Live | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [minutes, setMinutes] = useState(30);
  const [replicas, setReplicas] = useState<number | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    get<MapGeometry>("/api/map").then(setGeo).catch((e) => setMessage(String(e)));
    get<{ replicas: number }>("/api/serving").then((r) => setReplicas(r.replicas)).catch(() => {});
    return liveSocket(setLive);
  }, []);

  const states = useMemo(
    () => new Map((live?.lights ?? []).map((l) => [l.tls_id, l])),
    [live],
  );
  const overridden = useMemo(
    () => new Set((live?.overrides ?? []).map((o) => o.tls_id)),
    [live],
  );
  const counts = useMemo(() => {
    const c = { cloud: 0, fallback: 0, override: 0, native: 0 };
    for (const light of geo?.lights ?? []) c[category(states.get(light.tls_id), overridden.has(light.tls_id))]++;
    return c;
  }, [geo, states, overridden]);
  const any = live?.lights[0];
  const chosen = selected ? states.get(selected) : undefined;

  const act = async (run: () => Promise<unknown>, done: string) => {
    try {
      await run();
      setMessage(done);
    } catch (e) {
      setMessage(String(e));
    }
  };

  return (
    <div className="live">
      <div className="map">
        {geo ? (
          <MapContainer bounds={geo.bounds} style={{ height: "100%", width: "100%" }}>
            <TileLayer
              attribution="&copy; OpenStreetMap"
              url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            />
            {geo.lanes.map((lane) => (
              <Polyline key={lane.id} positions={lane.coords} pathOptions={{ color: "#94a3b8", weight: 1 }} />
            ))}
            {geo.lights.map((light) => {
              const state = states.get(light.tls_id);
              const colour = COLOURS[category(state, overridden.has(light.tls_id))];
              return (
                <CircleMarker
                  key={light.tls_id}
                  center={[light.lat, light.lon]}
                  radius={5 + 15 * (state?.queue_ratio ?? 0)}
                  pathOptions={{ color: colour, fillColor: colour, fillOpacity: 0.7, weight: selected === light.tls_id ? 3 : 1 }}
                  eventHandlers={{ click: () => setSelected(light.tls_id) }}
                >
                  <Tooltip>
                    {light.tls_id}
                    {state
                      ? ` · ${state.link} · ${state.program} · ${state.mode} · hàng chờ ${(100 * state.queue_ratio).toFixed(0)} %`
                      : ""}
                  </Tooltip>
                </CircleMarker>
              );
            })}
          </MapContainer>
        ) : (
          <p>Đang tải bản đồ…</p>
        )}
      </div>

      <aside>
        <h2>Live</h2>
        <p>
          {any ? `Vòng ${any.run_id} · giây ${any.sim_time}` : "Chưa có vòng Live nào"}
        </p>
        <ul className="legend">
          {LEGEND.map(([key, label]) => (
            <li key={key}>
              <span className="dot" style={{ background: COLOURS[key] }} /> {label}: {counts[key]}
            </li>
          ))}
        </ul>
        <p className="hint">Vòng tròn càng to, hàng chờ càng dài.</p>

        {selected && (
          <section>
            <h3>Đèn {selected}</h3>
            {chosen ? (
              <p>
                {chosen.link.toUpperCase()} · chương trình {chosen.program} · {chosen.mode}
                {chosen.model_version ? ` (${chosen.model_version})` : ""}
              </p>
            ) : (
              <p>Đèn này không do model điều khiển.</p>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                act(
                  () => change("POST", "/api/overrides", { tls_id: selected, reason, minutes }),
                  `Đã ghi đè ${selected} về native trong ${minutes} phút`,
                );
                setReason("");
              }}
            >
              <input placeholder="Lý do (bắt buộc)" value={reason} onChange={(e) => setReason(e.target.value)} required />
              <label>
                Phút <input type="number" min={1} max={1440} value={minutes} onChange={(e) => setMinutes(+e.target.value)} />
              </label>
              <button type="submit">Ghi đè về native</button>
            </form>
          </section>
        )}

        <section>
          <h3>Ghi đè đang có</h3>
          {(live?.overrides ?? []).length === 0 && <p className="hint">Không có.</p>}
          <ul>
            {(live?.overrides ?? []).map((o) => (
              <li key={o.tls_id + o.reason}>
                {o.tls_id} · {o.reason} · tới{" "}
                {o.until ? new Date(o.until).toLocaleTimeString("vi-VN") : `giây ${o.until_sim_time}`}{" "}
                <button onClick={() => act(() => change("DELETE", `/api/overrides/${o.tls_id}`), `Đã gỡ ghi đè ${o.tls_id}`)}>
                  Gỡ
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>Demo chịu lỗi</h3>
          <p>Policy Service: {replicas ?? "?"} bản sao</p>
          <button
            onClick={() =>
              act(async () => setReplicas((await change<{ replicas: number }>("POST", "/api/serving", { replicas: 0 })).replicas), "Đã tắt Policy Service")
            }
          >
            Tắt Policy Service
          </button>{" "}
          <button
            onClick={() =>
              act(async () => setReplicas((await change<{ replicas: number }>("POST", "/api/serving", { replicas: 1 })).replicas), "Đã bật lại Policy Service")
            }
          >
            Bật lại
          </button>
        </section>
        {message && <p className="message">{message}</p>}
      </aside>
    </div>
  );
}
