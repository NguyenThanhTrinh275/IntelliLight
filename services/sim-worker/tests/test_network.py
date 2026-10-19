import pytest

from intellilight_sim_worker.scenario.network import NetworkError, parse_network_xml


def junction(n_arms: int, states: list[str]):
    """Light T at node C with one incoming and one outgoing lane per arm; link i = arm i."""
    edges, conns = {}, []
    for i in range(n_arms):
        edges[f"in{i}"] = (f"A{i}", "C", 50.0)
        edges[f"out{i}"] = ("C", f"B{i}", 50.0)
        conns.append((f"in{i}_0", f"out{(i + 1) % n_arms}_0", "s", "T", i))
    return edges, conns, {"T": states}


@pytest.mark.parametrize(
    ("n", "states", "served"),
    [
        (2, ["Gr", "yr", "rG", "ry"], [["in0_0"], ["in1_0"]]),
        (3, ["Grr", "yrr", "rGr", "ryr", "rrG", "rry"], [["in0_0"], ["in1_0"], ["in2_0"]]),
        (
            4,
            ["GGrr", "yyrr", "rrGr", "rryr", "rrrG", "rrry", "rrgr", "rryr"],
            [["in0_0", "in1_0"], ["in2_0"], ["in3_0"], ["in2_0"]],
        ),
    ],
)
def test_green_phases_and_served_lanes(make_net, n, states, served) -> None:
    # architecture: lights with 2, 3 and 4 green phases are tested before mass runs
    net = make_net(*junction(n, states))
    light = net.lights["T"]
    assert light.n_green_phases == len(served)
    assert light.incoming_by_phase() == served
    assert light.green == [i for i, s in enumerate(states) if "y" not in s]
    assert light.nodes == {"C"}
    assert light.native_type == "actuated"


def test_outgoing_lanes_by_phase(make_net) -> None:
    net = make_net(*junction(2, ["Gr", "yr", "rG", "ry"]))
    assert net.lights["T"].outgoing_by_phase() == [["out1_0"], ["out0_0"]]
    assert net.lights["T"].outgoing() == ["out0_0", "out1_0"]
    assert net.lights["T"].incoming() == ["in0_0", "in1_0"]


def test_single_green_phase_light_needs_no_yellow(make_net) -> None:
    assert make_net(*junction(2, ["GG"])).lights["T"].n_green_phases == 1


def test_missing_yellow_between_greens_is_an_error(make_net) -> None:
    with pytest.raises(NetworkError, match="yellow"):
        make_net(*junction(2, ["Gr", "rr", "rG", "ry"]))


def test_green_phase_without_lane_is_an_error(make_net) -> None:
    edges, conns, _ = junction(2, [])
    with pytest.raises(NetworkError, match="serves no incoming lane"):
        make_net(edges, conns[:1], {"T": ["Gr", "yr", "rG", "ry"]})


def test_several_programs_are_an_error(make_net_xml) -> None:
    xml = make_net_xml(*junction(2, ["Gr", "yr", "rG", "ry"]))
    logic = xml[xml.index("<tlLogic") : xml.index("</tlLogic>") + len("</tlLogic>")]
    with pytest.raises(NetworkError, match="several programs"):
        second = logic.replace('programID="0"', 'programID="1"')
        parse_network_xml(xml.replace(logic, logic + second))


def test_branching_program_is_an_error(make_net_xml) -> None:
    xml = make_net_xml(*junction(2, ["Gr", "yr", "rG", "ry"]))
    with pytest.raises(NetworkError, match="branching"):
        parse_network_xml(xml.replace('state="yr"', 'state="yr" next="0"'))


def test_internal_edges_are_ignored(make_net_xml) -> None:
    xml = make_net_xml(*junction(2, ["Gr", "yr", "rG", "ry"]))
    internal = '<edge id=":C_0" function="internal"><lane id=":C_0_0" index="0" length="5"/></edge>'
    net = parse_network_xml(xml.replace("<net>", "<net>" + internal))
    assert ":C_0_0" not in net.lanes


def test_light_position_is_the_mean_of_its_nodes(make_net) -> None:
    edges, conns, lights = junction(2, ["Gr", "yr", "rG", "ry"])
    light = make_net(edges, conns, lights, {"C": ("traffic_light", 10.0, 20.0)}).lights["T"]
    assert (light.x, light.y) == (10.0, 20.0)


def test_lane_speed_limit_is_read(make_net) -> None:
    net = make_net(*junction(2, ["Gr", "yr", "rG", "ry"]))
    assert net.lanes["in0_0"].speed == 13.9


def test_via_length_follows_internal_lanes(make_net) -> None:
    edges, conns, lights = junction(2, ["Gr", "yr", "rG", "ry"])
    net = make_net(edges, conns, lights, vias={("in0_0", "out1_0"): [6.0, 4.5]})
    by_lanes = {(c.from_lane, c.to_lane): c for c in net.connections}
    assert net.via_length(by_lanes["in0_0", "out1_0"]) == 10.5
    assert net.via_length(by_lanes["in1_0", "out0_0"]) == 0.0
    assert all(not lane.startswith(":") for lane in net.lanes)
