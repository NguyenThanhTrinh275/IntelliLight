"""The map of the web from static/<map>/net.xml (D-046).

SUMO keeps a projected network: x, y in metres plus netOffset, in the UTM zone of its
projParameter. The web draws on latitude and longitude, so every lane shape and light position is
taken back through the inverse UTM projection (WGS84, Snyder's series); no projection library.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from typing import Any

_A = 6378137.0  # WGS84 semi-major axis
_F = 1 / 298.257223563
_K0 = 0.9996


def utm_to_latlon(
    easting: float, northing: float, zone: int, north: bool = True
) -> tuple[float, float]:
    e2 = _F * (2 - _F)
    ep2 = e2 / (1 - e2)
    x = easting - 500000.0
    y = northing if north else northing - 10000000.0
    m = y / _K0
    mu = m / (_A * (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    phi1 = (mu + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu)
            + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
            + (151 * e1**3 / 96) * math.sin(6 * mu)
            + (1097 * e1**4 / 512) * math.sin(8 * mu))  # fmt: skip
    sin1, cos1, tan1 = math.sin(phi1), math.cos(phi1), math.tan(phi1)
    n1 = _A / math.sqrt(1 - e2 * sin1**2)
    t1, c1 = tan1**2, ep2 * cos1**2
    r1 = _A * (1 - e2) / (1 - e2 * sin1**2) ** 1.5
    d = x / (n1 * _K0)
    lat = phi1 - (n1 * tan1 / r1) * (
        d**2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1**2 - 9 * ep2) * d**4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1**2 - 252 * ep2 - 3 * c1**2) * d**6 / 720
    )  # fmt: skip
    lon = (d - (1 + 2 * t1 + c1) * d**3 / 6
           + (5 - 2 * c1 + 28 * t1 - 3 * c1**2 + 8 * ep2 + 24 * t1**2) * d**5 / 120
           ) / cos1  # fmt: skip
    return math.degrees(lat), (zone - 1) * 6 - 180 + 3 + math.degrees(lon)


def _projection(root: ET.Element):
    location = root.find("location")
    zone = int(re.search(r"\+zone=(\d+)", location.get("projParameter")).group(1))
    south = "+south" in location.get("projParameter")
    dx, dy = (float(v) for v in location.get("netOffset").split(","))

    def to_latlon(x: float, y: float) -> list[float]:
        lat, lon = utm_to_latlon(x - dx, y - dy, zone, north=not south)
        return [round(lat, 7), round(lon, 7)]

    return to_latlon, location


def map_geometry(net_xml: bytes) -> dict[str, Any]:
    """{bounds: [[south, west], [north, east]], lanes: [{id, coords}], lights: [{tls_id, lat,
    lon}]}: every non-internal lane and every traffic light, at the mean of its nodes."""
    root = ET.fromstring(net_xml)
    to_latlon, location = _projection(root)
    x0, y0, x1, y1 = (float(v) for v in location.get("convBoundary").split(","))
    lanes = []
    for edge in root.iter("edge"):
        if edge.get("function") == "internal":
            continue
        for lane in edge.iter("lane"):
            points = [tuple(map(float, p.split(","))) for p in lane.get("shape").split()]
            lanes.append({"id": lane.get("id"), "coords": [to_latlon(x, y) for x, y in points]})
    nodes = {j.get("id"): (float(j.get("x")), float(j.get("y"))) for j in root.iter("junction")
             if j.get("type") != "internal"}  # fmt: skip
    ends = {e.get("id"): e.get("to") for e in root.iter("edge") if e.get("function") != "internal"}
    by_light: dict[str, set[str]] = defaultdict(set)
    for c in root.iter("connection"):
        if c.get("tl") and c.get("from") in ends:
            by_light[c.get("tl")].add(ends[c.get("from")])
    lights = []
    for tls_id in sorted(by_light):
        xs, ys = zip(*(nodes[n] for n in by_light[tls_id]), strict=True)
        lat, lon = to_latlon(sum(xs) / len(xs), sum(ys) / len(ys))
        lights.append({"tls_id": tls_id, "lat": lat, "lon": lon})
    return {"bounds": [to_latlon(x0, y0), to_latlon(x1, y1)], "lanes": lanes, "lights": lights}
