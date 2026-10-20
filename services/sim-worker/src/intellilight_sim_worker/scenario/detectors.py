"""Multi-lane E2 detectors on every lane of a light (architecture: Scenario Builder, D-007, D-019).

An incoming detector starts at the stop line and chains upstream through consecutive lanes until
it covers detector_max_len_m or reaches the light before it; an outgoing detector starts right
after the junction and chains downstream by the same rule. Where several lanes merge into (or a
lane splits into) more than one, the chain follows the straight connection (dir = s) and stops if
there is none. The covered length counts the junction-internal lanes between chained lanes, as
SUMO does. Identical coverages share one detector.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from xml.sax.saxutils import quoteattr

from intellilight_core.config import CONFIG

from .network import Network


class Stop(StrEnum):
    """Why a chain stopped before or at detector_max_len_m."""

    MAX_LENGTH = "max_length"
    LIGHT = "light"  # the next node is controlled by a light
    NO_STRAIGHT = "no_straight"  # merge or split without a single straight connection
    NETWORK_EDGE = "network_edge"  # no lane before (incoming) or after (outgoing)
    LOOP = "loop"


@dataclass(frozen=True)
class Coverage:
    lanes: tuple[str, ...]  # driving order, as SUMO expects in the lanes attribute
    pos: float  # start position on lanes[0]
    end_pos: float  # end position on lanes[-1]
    length: float
    stop: Stop

    @property
    def key(self) -> tuple[tuple[str, ...], float, float]:
        return self.lanes, round(self.pos, 2), round(self.end_pos, 2)


@dataclass(frozen=True)
class LaneDetector:
    """One dim_lane row before conversion to Arrow."""

    lane_id: str
    tls_id: str
    role: str
    phases: list[int]
    length_m: float
    detector_len_m: float
    detector_id: str
    detector_lanes: list[str]
    stop: Stop


def _chain(net: Network, lane_id: str, upstream: bool, max_len: float) -> Coverage:
    controlled = net.controlled_nodes
    chain = [lane_id]
    total = net.lanes[lane_id].length
    stop = Stop.MAX_LENGTH
    current = lane_id
    while total < max_len:
        edge = net.lane_edge(current)
        if (edge.from_node if upstream else edge.to_node) in controlled:
            stop = Stop.LIGHT
            break
        links = net.predecessors(current) if upstream else net.successors(current)
        if not links:
            stop = Stop.NETWORK_EDGE
            break
        if len(links) > 1:
            links = [c for c in links if c.direction == "s"]
            if len(links) != 1:
                stop = Stop.NO_STRAIGHT
                break
        following = links[0].from_lane if upstream else links[0].to_lane
        if following in chain:
            stop = Stop.LOOP
            break
        # SUMO also covers the junction-internal lanes between two chained lanes (D-019)
        gap = net.via_length(links[0])
        if total + gap >= max_len:
            break  # max length is reached inside the junction: end at the lane before it
        chain.append(following)
        total += gap + net.lanes[following].length
        current = following
    overshoot = max(0.0, total - max_len)
    if upstream:
        lanes = tuple(reversed(chain))
        pos, end_pos = overshoot, net.lanes[lane_id].length
    else:
        lanes = tuple(chain)
        pos, end_pos = 0.0, net.lanes[chain[-1]].length - overshoot
    return Coverage(lanes, pos, end_pos, min(total, max_len), stop)


def chain_upstream(net: Network, lane_id: str, max_len: float | None = None) -> Coverage:
    return _chain(net, lane_id, True, CONFIG.detector_max_len_m if max_len is None else max_len)


def chain_downstream(net: Network, lane_id: str, max_len: float | None = None) -> Coverage:
    return _chain(net, lane_id, False, CONFIG.detector_max_len_m if max_len is None else max_len)


def build_detectors(net: Network) -> tuple[dict[str, Coverage], list[LaneDetector]]:
    """Detectors by id, and one row per (lane, light, role); incoming rows come first."""
    detectors: dict[str, Coverage] = {}
    by_key: dict[tuple, str] = {}
    rows: list[LaneDetector] = []
    for role, chain, lanes_by_phase in (
        ("in", chain_upstream, lambda light: light.incoming_by_phase()),
        ("out", chain_downstream, lambda light: light.outgoing_by_phase()),
    ):
        for tls_id in sorted(net.lights):
            light = net.lights[tls_id]
            by_phase = lanes_by_phase(light)
            lanes = light.incoming() if role == "in" else light.outgoing()
            for lane_id in lanes:
                coverage = chain(net, lane_id)
                detector_id = by_key.get(coverage.key)
                if detector_id is None:
                    detector_id = f"e2{role}_{lane_id}"
                    detectors[detector_id] = coverage
                    by_key[coverage.key] = detector_id
                rows.append(
                    LaneDetector(
                        lane_id=lane_id,
                        tls_id=tls_id,
                        role=role,
                        phases=[k for k, served in enumerate(by_phase) if lane_id in served],
                        length_m=net.lanes[lane_id].length,
                        detector_len_m=coverage.length,
                        detector_id=detector_id,
                        detector_lanes=list(coverage.lanes),
                        stop=coverage.stop,
                    )
                )
    keys = [(r.lane_id, r.tls_id) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("a lane is both incoming and outgoing of the same light")
    return detectors, rows


def detectors_xml(detectors: dict[str, Coverage], output_file: str = "NUL") -> str:
    """detectors.add.xml; the worker reads values through libsumo, so file output is discarded."""
    period = CONFIG.decision_period_s
    lines = ["<additional>"]
    for detector_id in sorted(detectors):
        c = detectors[detector_id]
        lines.append(
            f"    <laneAreaDetector id={quoteattr(detector_id)} "
            f'lanes={quoteattr(" ".join(c.lanes))} pos="{c.pos:.2f}" endPos="{c.end_pos:.2f}" '
            f'period="{period}" file={quoteattr(output_file)} friendlyPos="true"/>'
        )
    lines.append("</additional>")
    return "\n".join(lines) + "\n"
