// Màn Thế hệ: the learning curve (model serving vs native), each generation's exam and FQE, the
// generation workflows with their steps, and the button that starts a generation.
import { useCallback, useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { change, get, type Generation, type GenerationDetail, type Workflow } from "./api";

const pct = (v: number | null) => (v === null ? "–" : `${(100 * v).toFixed(1)} %`);
const num = (v: number | null, digits = 3) => (v === null ? "–" : v.toFixed(digits));

export function GenerationsPage() {
  const [generations, setGenerations] = useState<Generation[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [detail, setDetail] = useState<GenerationDetail | null>(null);
  const [next, setNext] = useState(1);
  const [runs, setRuns] = useState(12);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    try {
      const gens = await get<Generation[]>("/api/generations");
      setGenerations(gens);
      setNext(Math.max(0, ...gens.map((g) => g.generation)) + 1);
      setWorkflows(await get<Workflow[]>("/api/workflows").catch(() => []));
    } catch (e) {
      setMessage(String(e));
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 10000);
    return () => clearInterval(timer);
  }, [load]);

  const curve = generations.map((g) => ({
    generation: g.generation,
    change: g.vs_native_pct_change === null ? null : 100 * g.vs_native_pct_change,
  }));

  // ticks every 5 % with 0 always in view: the line is read against native
  const values = curve.flatMap((c) => (c.change === null ? [] : [c.change]));
  const low = Math.min(0, Math.floor(Math.min(0, ...values) / 5) * 5);
  const high = Math.max(0, Math.ceil(Math.max(0, ...values) / 5) * 5);
  const ticks = Array.from({ length: (high - low) / 5 + 1 }, (_, i) => low + 5 * i);

  return (
    <div className="generations">
      <section>
        <h2>Đường cong học</h2>
        <p className="hint">
          Thay đổi thời gian chờ của model đang phục vụ so với native sau mỗi thế hệ (âm là tốt
          hơn); trống khi native vẫn phục vụ.
        </p>
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={curve} margin={{ top: 12, right: 24, bottom: 8, left: 8 }}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis
              dataKey="generation"
              padding={{ left: 24, right: 24 }}
              height={44}
              label={{ value: "Thế hệ", position: "insideBottom", offset: 0 }}
            />
            <YAxis
              width={64}
              domain={[ticks[0], ticks[ticks.length - 1]]}
              ticks={ticks}
              tickFormatter={(v: number) => `${v} %`}
            />
            <ReferenceLine y={0} stroke="#888" label={{ value: "native", position: "insideTopRight", fill: "#888" }} />
            <Tooltip formatter={(v) => `${Number(v).toFixed(1)} %`} />
            <Line dataKey="change" stroke="#2563eb" connectNulls dot />
          </LineChart>
        </ResponsiveContainer>
      </section>

      <section>
        <h2>Kỳ thi từng thế hệ</h2>
        <table>
          <thead>
            <tr>
              <th>Thế hệ</th>
              <th>Ứng viên</th>
              <th>Thăng cấp</th>
              <th>Phục vụ sau đó</th>
              <th>So với native</th>
              <th>Cận trên CI (điều kiện 1)</th>
              <th>Ô trễ (điều kiện 4)</th>
              <th>FQE log Live</th>
              <th>Return kỳ thi</th>
            </tr>
          </thead>
          <tbody>
            {generations.map((g) => (
              <tr
                key={g.generation}
                className="clickable"
                onClick={() => get<GenerationDetail>(`/api/generations/${g.generation}`).then(setDetail)}
              >
                <td>{g.generation}</td>
                <td>{g.candidate_version}</td>
                <td>{g.promoted ? "✓" : "✗"}</td>
                <td>{g.current_version ?? "native"}</td>
                <td>{pct(g.vs_native_pct_change)}</td>
                <td>{num(g.wait_ci_high)}</td>
                <td>{g.n_bad_cells}</td>
                <td>{num(g.fqe_value)}</td>
                <td>{num(g.exam_discounted_return)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {detail && (
          <div className="detail">
            <h3>KPI thế hệ {detail.generation}</h3>
            <table>
              <thead>
                <tr>
                  <th>Vai trò</th>
                  <th>Mức</th>
                  <th>Run</th>
                  <th>Chờ (s)</th>
                  <th>Đi (s)</th>
                  <th>Đến đích</th>
                  <th>Teleport</th>
                </tr>
              </thead>
              <tbody>
                {detail.kpi.map((k) => (
                  <tr key={`${k.role}-${k.demand}`}>
                    <td>{k.role}</td>
                    <td>{k.demand}</td>
                    <td>{k.n_runs}</td>
                    <td>{k.mean_wait_s.toFixed(1)}</td>
                    <td>{k.mean_travel_time_s.toFixed(1)}</td>
                    <td>{pct(k.arrival_rate)}</td>
                    <td>{k.n_teleports}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section>
        <h2>Chạy thế hệ</h2>
        <form
          className="row"
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              const r = await change<{ workflow: string }>("POST", "/api/generations", {
                generation: next,
                collect_runs: runs,
              });
              setMessage(`Đã gửi ${r.workflow}`);
              load();
            } catch (err) {
              setMessage(String(err));
            }
          }}
        >
          <label>
            Thế hệ <input type="number" min={0} value={next} onChange={(e) => setNext(+e.target.value)} />
          </label>
          <label>
            Số run thu thập{" "}
            <input type="number" min={1} max={100} value={runs} onChange={(e) => setRuns(+e.target.value)} />
          </label>
          <button type="submit">Chạy thế hệ</button>
        </form>
        {message && <p className="message">{message}</p>}
        {workflows.map((w) => (
          <div key={w.name} className="workflow">
            <div>
              <strong>{w.name}</strong> · thế hệ {w.generation ?? "?"} · {w.phase}
            </div>
            <div className="steps">
              {w.steps.map((s, i) => (
                <span key={i} className={`step ${s.phase?.toLowerCase()}`}>
                  {s.name} {s.seconds === null ? "…" : `${Math.round(s.seconds)} s`}
                </span>
              ))}
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}
