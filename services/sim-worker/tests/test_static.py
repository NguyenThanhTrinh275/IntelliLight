from pathlib import Path
from uuid import uuid4

import pyarrow.parquet as pq
import pytest
from fsspec.core import url_to_fs

from intellilight_core.config import CONFIG
from intellilight_core.model import Bindings
from intellilight_core.phases import is_green
from intellilight_core.storage import LakeLayout, has_success, join, read_bytes
from intellilight_sim_worker.scenario.check import SHORT_DETECTOR_M
from intellilight_sim_worker.scenario.detectors import Stop
from intellilight_sim_worker.scenario.network import parse_network, parse_network_xml
from intellilight_sim_worker.scenario.static import (
    build_static,
    default_bindings,
    dim_lane_table,
    dim_tls_table,
    native_program,
    publish_static,
)

REPO = Path(__file__).resolve().parents[3]
DBP = REPO / "scenarios" / "dbp" / "net.xml.gz"


def test_static_tables_follow_the_contract(make_net) -> None:
    edges = {"i0": ("A", "C", 60.0), "i1": ("B", "C", 60.0), "o": ("C", "D", 60.0)}
    conns = [("i0_0", "o_0", "s", "T", 0), ("i1_0", "o_0", "l", "T", 1)]
    net = make_net(
        edges,
        conns,
        {
            "T": ["Gr", "yr", "rG", "ry"],
        },
    )
    tls = dim_tls_table(net)
    assert tls.to_pylist()[0]["n_green_phases"] == 2
    from intellilight_sim_worker.scenario.detectors import build_detectors

    _, rows = build_detectors(net)
    lanes = dim_lane_table(rows).to_pylist()
    assert {(r["lane_id"], r["role"]) for r in lanes} == {("i0_0", "in"), ("i1_0", "in"),
                                                          ("o_0", "out")}  # fmt: skip


def test_single_phase_lights_are_bound_native(make_net) -> None:
    edges = {"i": ("A", "C", 60.0), "o": ("C", "D", 60.0), "j": ("E", "F", 60.0),
             "p": ("F", "G", 60.0), "k": ("H", "F", 60.0)}  # fmt: skip
    conns = [("i_0", "o_0", "s", "S", 0), ("j_0", "p_0", "s", "T", 0), ("k_0", "p_0", "l", "T", 1)]
    net = make_net(edges, conns, {"S": ["G"], "T": ["Gr", "yr", "rG", "ry"]})
    assert default_bindings(net) == Bindings({"S": "native", "T": "model"})


def test_dbp_map() -> None:
    # Regression for milestone 2 (architecture: Chuẩn bị bản đồ, D-005, D-019)
    static = build_static(DBP)
    n_green = [light.n_green_phases for light in static.network.lights.values()]
    assert len(n_green) == 56
    assert sum(n >= 2 for n in n_green) == 48
    assert sum(v == "model" for v in static.bindings.root.values()) == 48
    incoming = [r for r in static.lane_rows if r.role == "in"]
    assert len(incoming) == 245
    short = [r for r in incoming if r.detector_len_m < SHORT_DETECTOR_M]
    assert all(r.stop is not Stop.MAX_LENGTH for r in short)
    # every short detector sits on a native single-phase light or a roundabout ring
    for r in short:
        light = static.network.lights[r.tls_id]
        assert light.n_green_phases < 2 or r.stop is Stop.LOOP, r
    assert max(r.detector_len_m for r in static.lane_rows) == 150.0


def test_publish_static_writes_success_last_and_resets(make_net, tmp_path: Path) -> None:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    static = build_static(DBP)
    out = publish_static(static, DBP, "dbp", lake)
    assert has_success(out)
    fs, path = url_to_fs(out)
    names = sorted(p.rsplit("/", 1)[-1] for p in fs.ls(path, detail=False))
    assert names == ["_SUCCESS", "bindings.json", "detectors.add.xml", "dim_lane.parquet",
                     "dim_tls.parquet", "net.xml"]  # fmt: skip
    assert read_bytes(join(out, "net.xml")).lstrip().startswith(b"<?xml")
    fs.pipe(join(path, "stale.txt"), b"x")
    publish_static(static, DBP, "dbp", lake)
    assert not fs.exists(join(path, "stale.txt"))
    with fs.open(join(path, "dim_lane.parquet"), "rb") as f:
        assert pq.read_table(f).num_rows == len(static.lane_rows)


@pytest.mark.usefixtures("need_sumo")
def test_dbp_detectors_load_in_sumo(tmp_path: Path) -> None:
    from intellilight_sim_worker.scenario import sumo
    from intellilight_sim_worker.scenario.detectors import detectors_xml

    (tmp_path / "det.add.xml").write_text(detectors_xml(build_static(DBP).detectors))
    sumo.run([sumo.binary("sumo"), "-n", str(DBP), "-a", "det.add.xml", "--end", "5",
              "--no-step-log"], cwd=tmp_path)  # fmt: skip


@pytest.mark.usefixtures("need_libsumo")
def test_dbp_detector_lengths_match_sumo(tmp_path: Path) -> None:
    # dim_lane.detector_len_m is the length SUMO measures, junction-internal lanes included
    from intellilight_sim_worker.scenario import sumo
    from intellilight_sim_worker.scenario.detectors import detectors_xml

    static = build_static(DBP)
    (tmp_path / "det.add.xml").write_text(detectors_xml(static.detectors))
    ls = sumo.libsumo()
    ls.start([sumo.binary("sumo"), "-n", str(DBP), "-a", str(tmp_path / "det.add.xml"),
              "--no-step-log", "--no-warnings"])  # fmt: skip
    try:
        measured = {d: ls.lanearea.getLength(d) for d in static.detectors}
    finally:
        ls.close()
    for row in static.lane_rows:  # detectors.add.xml writes pos with 2 decimals
        assert measured[row.detector_id] == pytest.approx(row.detector_len_m, abs=0.1), row


_PROGRAM = """<net>
    <tlLogic id="T" type="actuated" programID="0" offset="0">
        <phase duration="6"  state="GGrr" minDur="5" maxDur="50"/>
        <phase duration="4"  state="yyrr"/>
        <phase duration="2"  state="rrrr"/>
        <phase duration="39" state="rrGG" minDur="13" maxDur="200"/>
        <phase duration="4"  state="rryy"/>
    </tlLogic>
    <tlLogic id="S" type="static" programID="0" offset="0">
        <phase duration="150" state="G"/>
        <phase duration="3"  state="y"/>
    </tlLogic>
</net>"""


def _phases(xml: str) -> list[dict[str, str]]:
    import xml.etree.ElementTree as ET

    return [dict(p.attrib) for p in ET.fromstring(xml).iter("phase")]


def test_native_program_keeps_the_controller_limits() -> None:
    # D-038: native greens last at least min green + 5 s and at most max green; yellow and
    # all-red phases and every other byte stay as they are
    low, high = CONFIG.native_min_green_s, CONFIG.max_green_s
    out = native_program(_PROGRAM)
    assert _phases(out) == [
        {"duration": f"{low}", "state": "GGrr", "minDur": f"{low}", "maxDur": "50"},
        {"duration": "4", "state": "yyrr"},
        {"duration": "2", "state": "rrrr"},
        {"duration": "39", "state": "rrGG", "minDur": f"{low}", "maxDur": f"{high}"},
        {"duration": "4", "state": "rryy"},
        {"duration": f"{high}", "state": "G"},
        {"duration": "3", "state": "y"},
    ]
    assert out.splitlines()[0] == "<net>" and len(out.splitlines()) == len(_PROGRAM.splitlines())
    assert native_program(out) == out


def test_dbp_native_greens_after_publish() -> None:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    out = publish_static(build_static(DBP), DBP, "dbp", lake)
    net = parse_network_xml(read_bytes(join(out, "net.xml")).decode())
    original = parse_network(DBP)
    assert set(net.lights) == set(original.lights)  # light ids stay as in the edited map
    greens = [p for light in net.lights.values() for p in light.phases if is_green(p.state)]
    assert len(greens) == 106
    assert all(p.min_dur >= CONFIG.native_min_green_s for p in greens)
    assert all(p.duration >= p.min_dur for p in greens)
    for tls_id, light in net.lights.items():  # yellow and all-red of the native program
        before = [p for p in original.lights[tls_id].phases if not is_green(p.state)]
        assert [p for p in light.phases if not is_green(p.state)] == before
