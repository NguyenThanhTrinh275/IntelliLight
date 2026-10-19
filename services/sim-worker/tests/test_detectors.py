import pytest

from intellilight_sim_worker.scenario.detectors import (
    Stop,
    build_detectors,
    chain_downstream,
    chain_upstream,
    detectors_xml,
)

TWO_PHASES = ["Gr", "yr", "rG", "ry"]


def approach(lengths: list[float], light_upstream: bool = False):
    """a0 -> a1 -> ... -> a(n-1) -> light T at C; a cross arm x gives T its second phase.

    Lane lengths are listed from the stop line upstream: lengths[0] is a0 (ends at C).
    """
    n = len(lengths)
    edges = {f"a{i}": (f"N{i + 1}", "C" if i == 0 else f"N{i}", lengths[i]) for i in range(n)}
    edges |= {"x": ("X", "C", 50.0), "out": ("C", "Z", 50.0)}
    conns = [(f"a{i + 1}_0", f"a{i}_0", "s", None, None) for i in range(n - 1)]
    conns += [("a0_0", "out_0", "s", "T", 0), ("x_0", "out_0", "r", "T", 1)]
    lights = {"T": TWO_PHASES}
    if light_upstream:  # U controls the node where the most upstream lane starts
        edges["u"] = ("U0", f"N{n}", 30.0)
        conns += [("u_0", f"a{n - 1}_0", "s", "U", 0)]
        lights["U"] = ["G"]
    return edges, conns, lights


def test_chain_reaches_max_length_through_consecutive_lanes(make_net) -> None:
    net = make_net(*approach([60.0, 50.0, 80.0]))
    c = chain_upstream(net, "a0_0")
    assert c.lanes == ("a2_0", "a1_0", "a0_0")  # driving order
    assert c.length == 150.0
    assert c.pos == pytest.approx(40.0)  # 190 m of lanes, keep the 150 m nearest the stop line
    assert c.end_pos == 60.0
    assert c.stop is Stop.MAX_LENGTH


def test_chain_counts_the_internal_lanes_of_crossed_junctions(make_net) -> None:
    # SUMO measures a multi-lane E2 over the junction-internal lanes between its lanes too, so
    # detector_len_m must include them or queue_ratio divides by too short a length (D-019)
    edges, conns, lights = approach([60.0, 50.0, 80.0])
    vias = {("a1_0", "a0_0"): [6.0, 4.0], ("a2_0", "a1_0"): [5.0]}
    c = chain_upstream(make_net(edges, conns, lights, vias=vias), "a0_0")
    assert c.lanes == ("a2_0", "a1_0", "a0_0")
    assert c.length == 150.0
    assert c.pos == pytest.approx(55.0)  # 60 + 10 + 50 + 5 + 80 = 205 m, trim 55 m upstream
    assert c.end_pos == 60.0


def test_chain_stops_before_a_junction_that_reaches_max_length(make_net) -> None:
    edges, conns, lights = approach([140.0, 50.0])
    c = chain_upstream(make_net(edges, conns, lights, vias={("a1_0", "a0_0"): [15.0]}), "a0_0")
    assert (c.lanes, c.length, c.stop) == (("a0_0",), 140.0, Stop.MAX_LENGTH)


def test_downstream_chain_counts_internal_lanes(make_net) -> None:
    edges = {"in": ("A", "C", 50.0), "x": ("X", "C", 50.0), "o1": ("C", "D", 100.0),
             "o2": ("D", "E", 100.0)}  # fmt: skip
    conns = [("in_0", "o1_0", "s", "T", 0), ("x_0", "o1_0", "l", "T", 1)]
    conns += [("o1_0", "o2_0", "s", None, None)]
    net = make_net(edges, conns, {"T": TWO_PHASES}, vias={("o1_0", "o2_0"): [8.0]})
    c = chain_downstream(net, "o1_0")
    assert (c.lanes, c.length) == (("o1_0", "o2_0"), 150.0)
    assert c.end_pos == pytest.approx(42.0)


def test_long_lane_alone_covers_max_length(make_net) -> None:
    c = chain_upstream(make_net(*approach([210.0])), "a0_0")
    assert (c.lanes, c.pos, c.end_pos, c.length) == (("a0_0",), 60.0, 210.0, 150.0)


def test_chain_stops_at_the_light_before(make_net) -> None:
    c = chain_upstream(make_net(*approach([20.0, 10.0], light_upstream=True)), "a0_0")
    assert c.lanes == ("a1_0", "a0_0")
    assert c.length == 30.0
    assert c.stop is Stop.LIGHT


def test_chain_stops_at_the_network_edge(make_net) -> None:
    c = chain_upstream(make_net(*approach([20.0, 10.0])), "a0_0")
    assert c.length == 30.0
    assert c.stop is Stop.NETWORK_EDGE


@pytest.mark.parametrize(
    ("dirs", "expected", "stop"),
    [
        (("s", "r"), ("m_0", "a0_0"), Stop.NETWORK_EDGE),  # merge: follow the straight lane
        (("l", "r"), ("a0_0",), Stop.NO_STRAIGHT),  # no straight connection: stop (D-019)
        (("s", "s"), ("a0_0",), Stop.NO_STRAIGHT),  # two straight lanes: ambiguous, stop
    ],
)
def test_merge_follows_the_straight_connection(make_net, dirs, expected, stop) -> None:
    edges, conns, lights = approach([20.0])
    edges |= {"m": ("M", "N1", 40.0), "k": ("K", "N1", 40.0)}
    conns += [("m_0", "a0_0", dirs[0], None, None), ("k_0", "a0_0", dirs[1], None, None)]
    c = chain_upstream(make_net(edges, conns, lights), "a0_0")
    assert c.lanes == expected
    assert c.stop is stop


def test_roundabout_chain_stops_on_loop(make_net) -> None:
    edges, conns, lights = approach([10.0])
    edges |= {"r1": ("N1", "R", 10.0), "r2": ("R", "N1", 10.0)}
    # upstream of a0 is r2, upstream of r2 is r1, upstream of r1 is a0 again
    conns += [("r2_0", "a0_0", "s", None, None), ("r1_0", "r2_0", "s", None, None)]
    conns += [("a0_0", "r1_0", "s", None, None)]
    c = chain_upstream(make_net(edges, conns, lights), "a0_0")
    assert c.stop is Stop.LOOP
    assert c.lanes == ("r1_0", "r2_0", "a0_0")


def test_downstream_chain_starts_after_the_junction(make_net) -> None:
    edges = {
        "in": ("A", "C", 50.0),
        "x": ("X", "C", 50.0),
        "o1": ("C", "D", 100.0),
        "o2": ("D", "E", 100.0),
    }
    conns = [("in_0", "o1_0", "s", "T", 0), ("x_0", "o1_0", "l", "T", 1)]
    conns += [("o1_0", "o2_0", "s", None, None)]
    c = chain_downstream(make_net(edges, conns, {"T": TWO_PHASES}), "o1_0")
    assert c.lanes == ("o1_0", "o2_0")
    assert (c.pos, c.end_pos, c.length) == (0.0, 50.0, 150.0)


def corridor(link_len: float):
    """Two lights A -> L -> B; L is an outgoing lane of A and an incoming lane of B."""
    edges = {
        "ia": ("P", "A", 50.0),
        "xa": ("Q", "A", 50.0),
        "L": ("A", "B", link_len),
        "xb": ("R", "B", 50.0),
        "ob": ("B", "S", 50.0),
    }
    conns = [("ia_0", "L_0", "s", "A", 0), ("xa_0", "L_0", "r", "A", 1)]
    conns += [("L_0", "ob_0", "s", "B", 0), ("xb_0", "ob_0", "l", "B", 1)]
    return edges, conns, {"A": TWO_PHASES, "B": TWO_PHASES}


def test_lane_between_two_lights_has_two_rows_and_one_shared_detector(make_net) -> None:
    detectors, rows = build_detectors(make_net(*corridor(80.0)))
    link = {(r.tls_id, r.role): r for r in rows if r.lane_id == "L_0"}
    assert set(link) == {("A", "out"), ("B", "in")}
    assert link["A", "out"].detector_id == link["B", "in"].detector_id == "e2in_L_0"
    assert link["A", "out"].phases == [0, 1]  # both phases of A send vehicles into L
    assert link["B", "in"].phases == [0]
    assert len(rows) - len(detectors) == 1


def test_long_lane_between_two_lights_has_two_detectors(make_net) -> None:
    _, rows = build_detectors(make_net(*corridor(400.0)))
    link = {(r.tls_id, r.role): r for r in rows if r.lane_id == "L_0"}
    assert link["A", "out"].detector_id != link["B", "in"].detector_id
    assert link["A", "out"].detector_len_m == link["B", "in"].detector_len_m == 150.0


def test_incoming_rows_come_first_and_cover_every_lane(make_net) -> None:
    _, rows = build_detectors(make_net(*corridor(80.0)))
    roles = [r.role for r in rows]
    assert roles == sorted(roles)  # "in" < "out"
    assert {(r.lane_id, r.tls_id) for r in rows if r.role == "in"} == {
        ("ia_0", "A"), ("xa_0", "A"), ("L_0", "B"), ("xb_0", "B"),
    }  # fmt: skip


def test_detectors_xml(make_net) -> None:
    detectors, _ = build_detectors(make_net(*approach([60.0, 50.0, 80.0])))
    xml = detectors_xml(detectors)
    assert 'id="e2in_a0_0" lanes="a2_0 a1_0 a0_0" pos="40.00" endPos="60.00" period="5"' in xml
    assert xml.startswith("<additional>") and xml.rstrip().endswith("</additional>")
