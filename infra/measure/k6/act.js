// E2 (architecture: Thí nghiệm và cách đo, D-050): LIGHTS lights, each asking the Policy Service
// once every 5 s, as a constant arrival rate of RATE requests a second for DURATION. The states
// are real lessons (states.json, from infra/measure/e2_states.py) with the served model's
// signature. The summary is one JSON line on stdout for infra/measure/e2.py.
import http from "k6/http";
import { check } from "k6";
import { SharedArray } from "k6/data";

const states = new SharedArray("states", () => JSON.parse(open("/scripts/states.json")).states);
const signature = JSON.parse(open("/scripts/states.json")).signature;
const rate = parseInt(__ENV.RATE, 10);

export const options = {
  discardResponseBodies: true,
  summaryTrendStats: ["med", "p(95)", "p(99)", "max"],
  scenarios: {
    lights: {
      executor: "constant-arrival-rate",
      rate: rate,
      timeUnit: "1s",
      duration: __ENV.DURATION,
      preAllocatedVUs: Math.max(10, Math.ceil(rate / 10)),
      maxVUs: Math.max(50, rate),
    },
  },
};

export default function () {
  const s = states[Math.floor(Math.random() * states.length)];
  const body = JSON.stringify({ tls_id: s.tls_id, state: s.state, signature: signature });
  const res = http.post(__ENV.URL, body, {
    headers: { "Content-Type": "application/json" },
    timeout: "2s",
  });
  check(res, { "status 200": (r) => r.status === 200 });
}

export function handleSummary(data) {
  const m = data.metrics;
  const t = m.http_req_duration.values;
  const out = {
    k6: "e2",
    lights: parseInt(__ENV.LIGHTS, 10),
    rate: rate,
    p50_ms: t.med,
    p95_ms: t["p(95)"],
    p99_ms: t["p(99)"],
    max_ms: t.max,
    error_rate: m.http_req_failed.values.rate,
    requests: m.http_reqs.values.count,
    rps: m.http_reqs.values.rate,
    dropped: m.dropped_iterations ? m.dropped_iterations.values.count : 0,
  };
  return { stdout: JSON.stringify(out) + "\n" };
}
