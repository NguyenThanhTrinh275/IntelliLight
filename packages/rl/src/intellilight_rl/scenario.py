"""Immutable network catalogue and cached, strictly validated vehicle routes."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


@dataclass
class Scenario:
    net: Path
    routes: Path
    signals: list[dict]
    lane_lengths: dict[str, float]
    manifest: dict

    @property
    def controlled(self) -> list[dict]:
        return [s for s in self.signals if len(s["greens"]) >= 2]

    @property
    def max_phases(self) -> int:
        return max(len(s["greens"]) for s in self.controlled)


def read_network(net: Path) -> tuple[list[dict], dict[str, float]]:
    opener = gzip.open if net.suffix == ".gz" else open
    with opener(net, "rt") as stream:
        root = ET.parse(stream).getroot()
    lengths = {lane.attrib["id"]: float(lane.attrib["length"]) for lane in root.findall("./edge/lane")}
    connections: dict[str, list[dict]] = {}
    for conn in root.findall("connection"):
        if "tl" in conn.attrib:
            connections.setdefault(conn.attrib["tl"], []).append({
                "index": int(conn.attrib["linkIndex"]),
                "incoming": f"{conn.attrib['from']}_{conn.attrib['fromLane']}",
                "outgoing": f"{conn.attrib['to']}_{conn.attrib['toLane']}",
            })
    signals = []
    for logic in root.findall("tlLogic"):
        sid = logic.attrib["id"]
        if any(s["id"] == sid for s in signals):
            raise ValueError(f"Multiple programs for {sid}: select a program explicitly before training")
        phases = [{"state": p.attrib["state"], "duration": float(p.attrib["duration"])} for p in logic.findall("phase")]
        for p in logic.findall("phase"):
            if p.get("next"):
                raise ValueError(f"Branched program at {sid} is unsupported")
        greens = [i for i, p in enumerate(phases) if "y" not in p["state"] and any(c in "Gg" for c in p["state"])]
        links = connections.get(sid, [])
        served = []
        for i in greens:
            state = phases[i]["state"]
            movements = [c for c in links if state[c["index"]] in "Gg"]
            served.append({"incoming": sorted({c["incoming"] for c in movements}),
                           "outgoing": sorted({c["outgoing"] for c in movements})})
        if len(greens) >= 2:
            for j, i in enumerate(greens):
                k = (i + 1) % len(phases)
                next_green = greens[(j + 1) % len(greens)]
                clearance = []
                while k != next_green:
                    clearance.append(phases[k])
                    k = (k + 1) % len(phases)
                if not clearance or not any("y" in p["state"] for p in clearance):
                    raise ValueError(f"Missing native yellow transition at {sid}, phase {i}")
                if any(p["duration"] <= 0 or not p["duration"].is_integer() for p in clearance):
                    raise ValueError(f"Unsupported clearance duration at {sid}")
                if not served[j]["incoming"]:
                    raise ValueError(f"Green phase without incoming lanes: {sid}")
        signals.append({"id": sid, "program_id": logic.attrib["programID"],
                        "native_type": logic.attrib["type"], "phases": phases, "greens": greens,
                        "served": served, "incoming": sorted({c["incoming"] for c in links}),
                        "control": "shared_dqn" if len(greens) >= 2 else "native",
                        "reason": None if len(greens) >= 2 else "fewer_than_two_green_phases"})
    return sorted(signals, key=lambda s: s["id"]), lengths


def prepare_scenario(directory: Path, cache_dir: Path, routing_seed: int = 1234) -> Scenario:
    directory = directory.resolve()
    net = directory / "osm.net.xml.gz"
    sources = [directory / f"osm.{kind}.trips.xml" for kind in ("bus", "motorcycle", "passenger")]
    hashes = {p.name: digest(p) for p in [net, *sources]}
    router = shutil.which("duarouter")
    if not router:
        raise FileNotFoundError("Install SUMO with duarouter and add it to PATH")
    router_version = subprocess.check_output([router, "--version"], text=True).splitlines()[0]
    key_data = {"inputs": hashes, "routing_seed": routing_seed, "router_version": router_version}
    key = hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()[:20]
    cache = cache_dir.resolve() / key
    route = cache / "traffic.rou.xml"
    metadata_path = cache / "routes.json"
    if not route.exists() or not metadata_path.exists() or json.loads(metadata_path.read_text())["route_sha256"] != digest(route):
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as temporary:
            generated = Path(temporary) / "traffic.rou.xml"
            command = [router, "--net-file", str(net), "--route-files", ",".join(map(str, sources)),
                       "--output-file", str(generated), "--seed", str(routing_seed),
                       "--ignore-errors", "false", "--no-step-log", "true"]
            with (cache / "routing.log").open("w") as log:
                result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
            if result.returncode:
                raise RuntimeError(f"Route validation failed: {cache / 'routing.log'}")
            shutil.move(str(generated), route)
            write_json(metadata_path, {**key_data, "route_sha256": digest(route)})
    signals, lengths = read_network(net)
    if not any(s["control"] == "shared_dqn" for s in signals):
        raise ValueError("No traffic lights with at least two green phases")
    vehicles = ET.parse(route).getroot().findall("vehicle")
    departures = [float(v.attrib["depart"]) for v in vehicles]
    manifest = {"scenario_id": directory.name, "schema_version": 1, **key_data,
                "net_file": str(net), "route_file": str(route), "route_sha256": digest(route),
                "vehicles": len(vehicles), "last_departure_s": max(departures),
                "controlled_ts_ids": [s["id"] for s in signals if s["control"] == "shared_dqn"],
                "native_ts_ids": [s["id"] for s in signals if s["control"] == "native"], "signals": signals}
    return Scenario(net, route, signals, lengths, manifest)
