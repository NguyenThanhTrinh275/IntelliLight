"""Read a SUMO net.xml into the facts the Scenario Builder needs (architecture: Scenario Builder).

Plain ElementTree, no sumolib: lights, their green phases (intellilight_core.phases), the
incoming and outgoing lanes each green phase serves, and the junction-internal lanes a connection
crosses (a multi-lane E2 detector covers them too).
"""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from intellilight_core.phases import green_phases


class NetworkError(ValueError):
    pass


@dataclass(frozen=True)
class Lane:
    id: str
    edge: str
    index: int
    length: float
    speed: float  # speed limit, m/s


@dataclass(frozen=True)
class Edge:
    id: str
    from_node: str
    to_node: str
    lanes: tuple[str, ...]
    name: str | None


@dataclass(frozen=True)
class Connection:
    from_lane: str
    to_lane: str
    direction: str  # SUMO dir: s, l, r, t, L, R
    tls_id: str | None
    link_index: int | None
    via: str | None = None  # first junction-internal lane crossed


@dataclass(frozen=True)
class Phase:
    state: str
    duration: float
    min_dur: float | None


@dataclass
class TrafficLight:
    id: str
    program_id: str
    native_type: str
    phases: list[Phase]
    green: list[int]  # tlLogic indices of green phases, in native order
    links: dict[int, list[Connection]] = field(default_factory=dict)
    nodes: set[str] = field(default_factory=set)
    x: float = 0.0
    y: float = 0.0

    @property
    def n_green_phases(self) -> int:
        return len(self.green)

    def incoming_by_phase(self) -> list[list[str]]:
        """Incoming lanes with a green movement in each green phase (phase_index order)."""
        return [self._served(i, lambda c: c.from_lane) for i in self.green]

    def outgoing_by_phase(self) -> list[list[str]]:
        """Outgoing lanes that each green phase sends vehicles into."""
        return [self._served(i, lambda c: c.to_lane) for i in self.green]

    def incoming(self) -> list[str]:
        return sorted({c.from_lane for links in self.links.values() for c in links})

    def outgoing(self) -> list[str]:
        return sorted({c.to_lane for links in self.links.values() for c in links})

    def _served(self, phase: int, pick) -> list[str]:
        state = self.phases[phase].state
        return sorted(
            {pick(c) for index, links in self.links.items() if state[index] in "Gg" for c in links}
        )


@dataclass
class Network:
    lanes: dict[str, Lane]
    edges: dict[str, Edge]
    junctions: dict[str, tuple[str, float, float]]  # id -> (type, x, y)
    connections: list[Connection]
    lights: dict[str, TrafficLight]
    internal_length: dict[str, float] = field(default_factory=dict)  # internal lane -> length
    internal_next: dict[str, str] = field(default_factory=dict)  # internal lane -> next one

    def via_length(self, connection: Connection) -> float:
        """Length of the junction-internal lanes between the two lanes of a connection."""
        total, lane, seen = 0.0, connection.via, set()
        while lane is not None and lane not in seen:
            seen.add(lane)
            total += self.internal_length[lane]
            lane = self.internal_next.get(lane)
        return total

    @property
    def controlled_nodes(self) -> set[str]:
        return {node for light in self.lights.values() for node in light.nodes}

    def lane_edge(self, lane_id: str) -> Edge:
        return self.edges[self.lanes[lane_id].edge]

    def predecessors(self, lane_id: str) -> list[Connection]:
        return self._incoming.get(lane_id, [])

    def successors(self, lane_id: str) -> list[Connection]:
        return self._outgoing.get(lane_id, [])

    def __post_init__(self) -> None:
        self._incoming: dict[str, list[Connection]] = {}
        self._outgoing: dict[str, list[Connection]] = {}
        for c in self.connections:
            self._incoming.setdefault(c.to_lane, []).append(c)
            self._outgoing.setdefault(c.from_lane, []).append(c)


def _open(path: Path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")


def parse_network(path: Path) -> Network:
    with _open(path) as stream:
        return parse_network_xml(stream.read())


def parse_network_xml(data: bytes | str) -> Network:
    root = ET.fromstring(data)
    lanes: dict[str, Lane] = {}
    edges: dict[str, Edge] = {}
    internal_length: dict[str, float] = {}
    for e in root.iter("edge"):
        if e.get("function") == "internal":
            for lane in e.iter("lane"):
                internal_length[lane.get("id")] = float(lane.get("length"))
            continue
        lane_ids = []
        for lane in e.iter("lane"):
            lanes[lane.get("id")] = Lane(
                lane.get("id"),
                e.get("id"),
                int(lane.get("index")),
                float(lane.get("length")),
                float(lane.get("speed")),
            )
            lane_ids.append(lane.get("id"))
        edges[e.get("id")] = Edge(
            e.get("id"), e.get("from"), e.get("to"), tuple(lane_ids), e.get("name")
        )
    junctions = {
        j.get("id"): (j.get("type"), float(j.get("x")), float(j.get("y")))
        for j in root.iter("junction")
        if j.get("type") != "internal"
    }
    connections = []
    internal_next: dict[str, str] = {}
    for c in root.iter("connection"):
        from_lane = f"{c.get('from')}_{c.get('fromLane')}"
        if from_lane in internal_length and c.get("via"):
            internal_next[from_lane] = c.get("via")  # internal lane chained to the next one
        if c.get("from") not in edges or c.get("to") not in edges:
            continue  # connections of internal lanes
        connections.append(
            Connection(
                from_lane=from_lane,
                to_lane=f"{c.get('to')}_{c.get('toLane')}",
                direction=c.get("dir", ""),
                tls_id=c.get("tl"),
                link_index=int(c.get("linkIndex")) if c.get("linkIndex") is not None else None,
                via=c.get("via"),
            )
        )
    lights = _parse_lights(root, edges, lanes, junctions, connections)
    return Network(lanes, edges, junctions, connections, lights, internal_length, internal_next)


def _parse_lights(root, edges, lanes, junctions, connections) -> dict[str, TrafficLight]:
    lights: dict[str, TrafficLight] = {}
    for logic in root.iter("tlLogic"):
        tls_id = logic.get("id")
        if tls_id in lights:
            raise NetworkError(f"light {tls_id} has several programs; keep exactly one")
        phases = []
        for p in logic.iter("phase"):
            if p.get("next"):
                raise NetworkError(f"light {tls_id} has a branching program (phase next)")
            min_dur = p.get("minDur")
            phases.append(
                Phase(p.get("state"), float(p.get("duration")), float(min_dur) if min_dur else None)
            )
        lights[tls_id] = TrafficLight(
            id=tls_id,
            program_id=logic.get("programID"),
            native_type=logic.get("type"),
            phases=phases,
            green=green_phases([p.state for p in phases]),
        )
    for c in connections:
        if c.tls_id is None:
            continue
        light = lights.get(c.tls_id)
        if light is None:
            raise NetworkError(f"connection refers to unknown light {c.tls_id}")
        light.links.setdefault(c.link_index, []).append(c)
        light.nodes.add(edges[lanes[c.from_lane].edge].to_node)
    for light in lights.values():
        _check_light(light)
        xs = [junctions[n][1] for n in light.nodes]
        ys = [junctions[n][2] for n in light.nodes]
        light.x, light.y = sum(xs) / len(xs), sum(ys) / len(ys)
    return lights


def _check_light(light: TrafficLight) -> None:
    if not light.links:
        raise NetworkError(f"light {light.id} controls no links")
    if not light.green:
        raise NetworkError(f"light {light.id} has no green phase")
    width = len(light.phases[0].state)
    if any(len(p.state) != width for p in light.phases) or max(light.links) >= width:
        raise NetworkError(f"light {light.id}: phase states do not cover its link indices")
    for k, lanes in enumerate(light.incoming_by_phase()):
        if not lanes:
            raise NetworkError(f"light {light.id}: green phase {k} serves no incoming lane")
    if light.n_green_phases >= 2:
        for k, start in enumerate(light.green):
            end = light.green[(k + 1) % light.n_green_phases]
            i, clearance = (start + 1) % len(light.phases), []
            while i != end:
                clearance.append(light.phases[i].state)
                i = (i + 1) % len(light.phases)
            if not any("y" in s for s in clearance):
                raise NetworkError(f"light {light.id}: no yellow after green phase {k}")
