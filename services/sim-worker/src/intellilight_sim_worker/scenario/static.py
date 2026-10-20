"""Per-map outputs of the Scenario Builder: static/<map>/ (architecture: Bố cục bucket).

net.xml, detectors.add.xml, dim_tls.parquet, dim_lane.parquet and the default bindings.json, all
written through fsspec; _SUCCESS is written last and a rebuild resets exactly this directory.
net.xml is the map with its native green phases held to the controller limits (D-038).
"""

from __future__ import annotations

import gzip
import io
import re
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.model import BINDINGS_FILE, Bindings
from intellilight_core.phases import is_green
from intellilight_core.schema import SCHEMAS, validate
from intellilight_core.storage import LakeLayout, join, mark_success, reset_dir, write_bytes

from .detectors import Coverage, LaneDetector, build_detectors, detectors_xml
from .network import Network, parse_network

NET_FILE = "net.xml"
DETECTORS_FILE = "detectors.add.xml"
DIM_TLS_FILE = "dim_tls.parquet"
DIM_LANE_FILE = "dim_lane.parquet"

_PHASE = re.compile(r"<phase\b[^>]*>")
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_GREEN_TIMES = ("duration", "minDur", "maxDur")


@dataclass
class StaticMap:
    network: Network
    detectors: dict[str, Coverage]
    lane_rows: list[LaneDetector]
    dim_tls: pa.Table
    dim_lane: pa.Table
    bindings: Bindings


def dim_tls_table(net: Network) -> pa.Table:
    rows = [
        {
            "tls_id": light.id,
            "x": light.x,
            "y": light.y,
            "n_green_phases": light.n_green_phases,
            "native_type": light.native_type,
        }
        for light in sorted(net.lights.values(), key=lambda light: light.id)
    ]
    table = pa.Table.from_pylist(rows, schema=SCHEMAS["dim_tls"])
    validate("dim_tls", table)
    return table


def dim_lane_table(rows: list[LaneDetector]) -> pa.Table:
    records = [
        {
            "lane_id": r.lane_id,
            "tls_id": r.tls_id,
            "role": r.role,
            "phases": r.phases,
            "length_m": r.length_m,
            "detector_len_m": r.detector_len_m,
            "detector_id": r.detector_id,
            "detector_lanes": r.detector_lanes,
        }
        for r in rows
    ]
    table = pa.Table.from_pylist(records, schema=SCHEMAS["dim_lane"])
    validate("dim_lane", table)
    return table


def default_bindings(net: Network) -> Bindings:
    """Lights with one green phase have no real KEEP/NEXT choice and stay native (D-005)."""
    return Bindings(
        {
            tls_id: "model" if light.n_green_phases >= 2 else "native"
            for tls_id, light in sorted(net.lights.items())
        }
    )


def native_program(net_xml: str, config: CoreConfig = CONFIG) -> str:
    """The net with every native green phase held to [native_min_green_s, max_green_s] (D-038).

    duration, minDur and maxDur of green phases are clamped in place; yellow and all-red phases
    and the rest of the file are left byte for byte, so light ids and programs stay the same.
    """
    low, high = config.native_min_green_s, config.max_green_s

    def clamp_attr(match: re.Match[str]) -> str:
        name, value = match.groups()
        if name not in _GREEN_TIMES:
            return match.group(0)
        seconds = min(max(float(value), low), high)
        if seconds == float(value):
            return match.group(0)
        return f'{name}="{int(seconds) if seconds.is_integer() else seconds}"'

    def clamp_phase(match: re.Match[str]) -> str:
        tag = match.group(0)
        if not is_green(dict(_ATTR.findall(tag)).get("state", "")):
            return tag
        return _ATTR.sub(clamp_attr, tag)

    return _PHASE.sub(clamp_phase, net_xml)


def build_static(net_path: Path) -> StaticMap:
    return build_static_from_network(parse_network(net_path))


def build_static_from_network(net: Network) -> StaticMap:
    detectors, rows = build_detectors(net)
    return StaticMap(
        network=net,
        detectors=detectors,
        lane_rows=rows,
        dim_tls=dim_tls_table(net),
        dim_lane=dim_lane_table(rows),
        bindings=default_bindings(net),
    )


def _parquet_bytes(table: pa.Table) -> bytes:
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    return buffer.getvalue()


def publish_static(static: StaticMap, net_path: Path, map_id: str, lake: LakeLayout) -> str:
    """Write static/<map>/ and return its URL."""
    out = lake.static_dir(map_id)
    reset_dir(out)
    raw = net_path.read_bytes()
    net_xml = (gzip.decompress(raw) if net_path.suffix == ".gz" else raw).decode()
    write_bytes(join(out, NET_FILE), native_program(net_xml).encode())
    write_bytes(join(out, DETECTORS_FILE), detectors_xml(static.detectors).encode())
    write_bytes(join(out, DIM_TLS_FILE), _parquet_bytes(static.dim_tls))
    write_bytes(join(out, DIM_LANE_FILE), _parquet_bytes(static.dim_lane))
    write_bytes(join(out, BINDINGS_FILE), static.bindings.model_dump_json(indent=2).encode())
    mark_success(out)
    return out
