"""The map of the web: SUMO's projected coordinates back to latitude and longitude (D-046)."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from intellilight_backend.geo import map_geometry, utm_to_latlon

REPO = Path(__file__).resolve().parents[3]
DBP = REPO / "scenarios" / "dbp" / "net.xml.gz"


def test_utm_inverse_on_the_central_meridian() -> None:
    """By definition: easting 500 000 m is the central meridian (105 E in zone 48), northing 0
    the equator."""
    assert utm_to_latlon(500000.0, 0.0, zone=48) == pytest.approx((0.0, 105.0), abs=1e-9)
    lat, lon = utm_to_latlon(500000.0, 1105412.49, zone=48)  # 0.9996 x meridian arc to 10 N
    assert (lat, lon) == pytest.approx((10.0, 105.0), abs=1e-5)


def test_dbp_corners_land_on_its_osm_boundary() -> None:
    """net.xml keeps the lon/lat box it was imported from (origBoundary). The projected box starts
    at the same south-west corner; netedit later cut the map (D-036), so its north-east corner
    lies inside the original box."""
    geo = map_geometry(gzip.decompress(DBP.read_bytes()))
    (south, west), (north, east) = geo["bounds"]
    assert (west, south) == pytest.approx((106.677790, 10.773909), abs=3e-4)
    assert west < east <= 106.701459 and south < north <= 10.793603


def test_dbp_lights_and_lanes() -> None:
    geo = map_geometry(gzip.decompress(DBP.read_bytes()))
    assert len(geo["lights"]) == 56  # every signalised node, 48 of them model-controlled
    (south, west), (north, east) = geo["bounds"]
    for light in geo["lights"]:
        assert south <= light["lat"] <= north and west <= light["lon"] <= east
    assert len(geo["lanes"]) > 500
    assert all(len(lane["coords"]) >= 2 for lane in geo["lanes"])
    assert not any(lane["id"].startswith(":") for lane in geo["lanes"])  # no internal lanes
