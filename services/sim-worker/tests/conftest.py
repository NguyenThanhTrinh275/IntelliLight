from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from intellilight_sim_worker.scenario import sumo
from intellilight_sim_worker.scenario.network import Network, parse_network_xml

EdgeSpec = tuple[str, str, float]  # from node, to node, lane length (one lane, id <edge>_0)
ConnSpec = tuple[str, str, str, str | None, int | None]  # from lane, to lane, dir, tls, link
LANE_SPEED = 13.9


def net_xml(
    edges: dict[str, EdgeSpec],
    connections: list[ConnSpec],
    lights: dict[str, list[str]] | None = None,
    nodes: dict[str, tuple[str, float, float]] | None = None,
    vias: dict[tuple[str, str], list[float]] | None = None,
) -> str:
    """Minimal net.xml with the elements parse_network reads.

    vias maps (from lane, to lane) of a connection to the lengths of the internal lanes it
    crosses inside the junction, in driving order, as SUMO writes them with via attributes.
    """
    lights = lights or {}
    node_ids = sorted({n for f, t, _ in edges.values() for n in (f, t)})
    nodes = nodes or {}
    vias = vias or {}
    lines = ["<net>"]
    for edge_id, (f, t, length) in edges.items():
        lines.append(f'<edge id="{edge_id}" from="{f}" to="{t}">')
        lines.append(
            f'<lane id="{edge_id}_0" index="0" speed="{LANE_SPEED}" length="{length}"/></edge>'
        )
    internal_conns = []
    for k, ((_, to_lane), lengths) in enumerate(vias.items()):
        ids = [f":J{k}_{i}" for i in range(len(lengths))]
        for edge_id, length in zip(ids, lengths, strict=True):
            lines.append(f'<edge id="{edge_id}" function="internal">')
            lines.append(
                f'<lane id="{edge_id}_0" index="0" speed="{LANE_SPEED}" length="{length}"/></edge>'
            )
        te, tl = to_lane.rsplit("_", 1)
        for i, edge_id in enumerate(ids):
            via = f' via="{ids[i + 1]}_0"' if i + 1 < len(ids) else ""
            internal_conns.append(
                f'<connection from="{edge_id}" to="{te}" fromLane="0" toLane="{tl}"{via} dir="s"/>'
            )
    for tls_id, states in lights.items():
        lines.append(f'<tlLogic id="{tls_id}" type="actuated" programID="0" offset="0">')
        lines += [f'<phase duration="10" state="{s}" minDur="5"/>' for s in states]
        lines.append("</tlLogic>")
    for i, node in enumerate(node_ids):
        kind, x, y = nodes.get(node, ("priority", float(i), 0.0))
        lines.append(f'<junction id="{node}" type="{kind}" x="{x}" y="{y}"/>')
    via_index = {pair: k for k, pair in enumerate(vias)}
    for from_lane, to_lane, direction, tls, link in connections:
        fe, fl = from_lane.rsplit("_", 1)
        te, tl = to_lane.rsplit("_", 1)
        extra = f' tl="{tls}" linkIndex="{link}"' if tls else ""
        if (from_lane, to_lane) in via_index:
            extra += f' via=":J{via_index[from_lane, to_lane]}_0_0"'
        lines.append(
            f'<connection from="{fe}" to="{te}" fromLane="{fl}" toLane="{tl}" '
            f'dir="{direction}"{extra}/>'
        )
    lines += internal_conns
    lines.append("</net>")
    return "\n".join(lines)


@pytest.fixture
def make_net() -> Callable[..., Network]:
    def build(*args, **kwargs) -> Network:
        return parse_network_xml(net_xml(*args, **kwargs))

    return build


@pytest.fixture
def make_net_xml() -> Callable[..., str]:
    return net_xml


@pytest.fixture
def need_sumo() -> None:
    if not sumo.available():
        pytest.skip("SUMO is not installed")


@pytest.fixture
def need_libsumo() -> None:
    if not (sumo.available() and sumo.libsumo_available()):
        pytest.skip("SUMO with libsumo is not installed")


_NODES = """<nodes>
    <node id="W2" x="-400" y="0"/>
    <node id="W" x="-120" y="0"/>
    <node id="C" x="0" y="0" type="traffic_light"/>
    <node id="E" x="300" y="0"/>
    <node id="N" x="0" y="250"/>
    <node id="S" x="0" y="-250"/>
</nodes>
"""
_EDGES = """<edges>
    <edge id="w2w" from="W2" to="W" numLanes="1" speed="13.9"/>
    <edge id="ww2" from="W" to="W2" numLanes="1" speed="13.9"/>
    <edge id="wc" from="W" to="C" numLanes="1" speed="13.9"/>
    <edge id="cw" from="C" to="W" numLanes="1" speed="13.9"/>
    <edge id="ec" from="E" to="C" numLanes="1" speed="13.9"/>
    <edge id="ce" from="C" to="E" numLanes="1" speed="13.9"/>
    <edge id="nc" from="N" to="C" numLanes="1" speed="13.9"/>
    <edge id="cn" from="C" to="N" numLanes="1" speed="13.9"/>
    <edge id="sc" from="S" to="C" numLanes="1" speed="13.9"/>
    <edge id="cs" from="C" to="S" numLanes="1" speed="13.9"/>
</edges>
"""


@pytest.fixture(scope="session")
def cross_net(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A real SUMO network: one signalised cross C, with a 2-edge western approach."""
    if not sumo.available():
        pytest.skip("SUMO is not installed")
    d = tmp_path_factory.mktemp("cross")
    (d / "n.nod.xml").write_text(_NODES)
    (d / "e.edg.xml").write_text(_EDGES)
    out = d / "net.xml.gz"
    subprocess.run(
        [
            sumo.binary("netconvert"), "-n", "n.nod.xml", "-e", "e.edg.xml", "-o", out.name,
            "--no-turnarounds", "true", "--tls.default-type", "actuated",
        ],
        cwd=d, check=True, capture_output=True,
    )  # fmt: skip
    return out


_CORRIDOR_NODES = """<nodes>
    <node id="W" x="-300" y="0"/>
    <node id="C1" x="0" y="0" type="traffic_light"/>
    <node id="C2" x="250" y="0" type="traffic_light"/>
    <node id="E" x="550" y="0"/>
    <node id="N1" x="0" y="200"/>
    <node id="S1" x="0" y="-200"/>
    <node id="N2" x="250" y="200"/>
    <node id="S2" x="250" y="-200"/>
</nodes>
"""


def _two_way(pairs: list[tuple[str, str]]) -> str:
    lines = ["<edges>"]
    for a, b in pairs:
        for f, t in ((a, b), (b, a)):
            lines.append(f'    <edge id="{f.lower()}{t.lower()}" from="{f}" to="{t}" '
                         'numLanes="1" speed="13.9"/>')  # fmt: skip
    return "\n".join([*lines, "</edges>"]) + "\n"


@pytest.fixture(scope="session")
def corridor_net(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A real SUMO network with two signalised crosses C1 and C2 on one corridor (sim-smoke)."""
    if not sumo.available():
        pytest.skip("SUMO is not installed")
    d = tmp_path_factory.mktemp("corridor")
    (d / "n.nod.xml").write_text(_CORRIDOR_NODES)
    pairs = [("W", "C1"), ("C1", "C2"), ("C2", "E"), ("N1", "C1"), ("C1", "S1"), ("N2", "C2"),
             ("C2", "S2")]  # fmt: skip
    (d / "e.edg.xml").write_text(_two_way(pairs))
    out = d / "net.xml.gz"
    subprocess.run(
        [
            sumo.binary("netconvert"), "-n", "n.nod.xml", "-e", "e.edg.xml", "-o", out.name,
            "--no-turnarounds", "true", "--tls.default-type", "actuated",
        ],
        cwd=d, check=True, capture_output=True,
    )  # fmt: skip
    return out
