from pathlib import Path

import pytest

from intellilight_core.schema import validate
from intellilight_sim_worker.worker.outputs import RunStats, read_probe, read_stats, read_trips

RUN = "g0-collect-000"

# Shapes copied from SUMO 1.27.1 output (finished, unfinished and undeparted vehicles)
TRIPINFO = """<?xml version="1.0" encoding="UTF-8"?>
<tripinfos>
    <tripinfo id="6" depart="20.00" departLane="a_0" departDelay="0.71" arrival="53.00" duration="33.00" routeLength="367.54" waitingTime="8.00" timeLoss="16.22" vType="motorcycle" vaporized=""/>
    <tripinfo id="409" depart="675.00" departLane="b_0" departDelay="0.43" arrival="-1.00" duration="325.00" routeLength="2472.76" waitingTime="110.00" timeLoss="192.16" vType="passenger" vaporized="end"/>
    <tripinfo id="630" depart="-1" departLane="" departDelay="0.29" arrival="-1.00" duration="0.00" routeLength="0.00" waitingTime="0.00" timeLoss="0.00" vType="motorcycle" vaporized="end"/>
</tripinfos>
"""  # noqa: E501

STATS = """<statistics>
    <vehicles loaded="647" inserted="630" running="118" waiting="3"/>
    <teleports total="2" jam="1" yield="1" wrongLane="0"/>
</statistics>
"""

FCD = """timestep_time;vehicle_id;vehicle_x;vehicle_y;vehicle_type;vehicle_speed;vehicle_pos;\
vehicle_lane
900.00;337;580.78;568.25;motorcycle;0.24;162.78;654858167#1_0
900.00;bus.7;426.05;1249.83;bus;8.22;12.31;:411925946_3_0
901.00;337;580.90;568.40;motorcycle;0.50;163.02;654858167#1_0
"""


def test_trips_keep_every_generated_vehicle(tmp_path: Path) -> None:
    (tmp_path / "tripinfo.xml").write_text(TRIPINFO)
    table = read_trips(tmp_path / "tripinfo.xml", RUN)
    validate("trip", table)
    rows = {r["veh_id"]: r for r in table.to_pylist()}
    assert rows["6"]["finished"] and rows["6"]["arrival"] == 53.0
    assert rows["6"]["waiting_time"] == 8.0 and rows["6"]["depart_delay"] == 0.71
    assert rows["409"]["arrival"] is None and not rows["409"]["finished"]  # D-018
    assert rows["409"]["duration"] == 325.0  # counted until the run stopped
    assert rows["630"]["depart"] is None and rows["630"]["vtype"] == "motorcycle"


def test_stats(tmp_path: Path) -> None:
    (tmp_path / "stats.xml").write_text(STATS)
    assert read_stats(tmp_path / "stats.xml") == RunStats(
        n_loaded=647, n_inserted=630, n_running=118, n_pending_insert=3, n_teleports=2
    )


def test_probe_from_fcd_csv(tmp_path: Path) -> None:
    (tmp_path / "fcd.csv").write_text(FCD)
    table = read_probe(tmp_path / "fcd.csv", RUN)
    validate("probe", table)
    rows = table.to_pylist()
    assert [(r["sim_time"], r["veh_id"]) for r in rows] == [(900, "337"), (900, "bus.7"),
                                                            (901, "337")]  # fmt: skip
    assert rows[0]["edge_id"] == "654858167#1" and rows[0]["lane_id"] == "654858167#1_0"
    assert rows[1]["edge_id"] == ":411925946_3"  # junction-internal lane
    assert rows[0]["x"] == pytest.approx(580.78) and rows[0]["pos"] == pytest.approx(162.78)


def test_probe_without_vehicles(tmp_path: Path) -> None:
    (tmp_path / "fcd.csv").write_text(FCD.splitlines()[0] + "\n")
    table = read_probe(tmp_path / "fcd.csv", RUN)
    validate("probe", table)
    assert table.num_rows == 0


def test_probe_rejects_off_second_timesteps(tmp_path: Path) -> None:
    (tmp_path / "fcd.csv").write_text(FCD.replace("901.00", "900.50"))
    with pytest.raises(ValueError, match="whole seconds"):
        read_probe(tmp_path / "fcd.csv", RUN)
