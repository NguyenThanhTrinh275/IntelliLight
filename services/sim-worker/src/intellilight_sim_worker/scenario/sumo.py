"""Locate SUMO binaries, tools and libsumo. SUMO_HOME is the standard SUMO variable; nothing is
hard-coded beyond the Debian/Ubuntu package location used as a fallback."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from functools import cache
from pathlib import Path
from types import ModuleType

_DEFAULT_SUMO_HOME = "/usr/share/sumo"


class SumoNotFound(RuntimeError):
    pass


def sumo_home() -> Path:
    home = Path(os.environ.get("SUMO_HOME", _DEFAULT_SUMO_HOME))
    if not (home / "tools").is_dir():
        raise SumoNotFound(f"set SUMO_HOME to a SUMO installation (tried {home})")
    return home


def binary(name: str) -> str:
    found = shutil.which(name) or shutil.which(name, path=str(sumo_home() / "bin"))
    if not found:
        raise SumoNotFound(f"{name} not found on PATH or in $SUMO_HOME/bin")
    return found


def tool(relative: str) -> Path:
    path = sumo_home() / "tools" / relative
    if not path.is_file():
        raise SumoNotFound(f"SUMO tool {relative} not found under {sumo_home()}")
    return path


def libsumo() -> ModuleType:
    """libsumo of the same SUMO installation as the binaries, from $SUMO_HOME/tools.

    No extra package: the SUMO build ships libsumo for the system Python 3.12, which the uv
    environment can load. Appended to sys.path so SUMO's tools never shadow installed packages.
    """
    tools = str(sumo_home() / "tools")
    if tools not in sys.path:
        sys.path.append(tools)
    try:
        import libsumo as module
    except ImportError as exc:
        raise SumoNotFound(f"libsumo not importable from {tools}: {exc}") from exc
    return module


def libsumo_available() -> bool:
    try:
        libsumo()
    except SumoNotFound:
        return False
    return True


def available() -> bool:
    try:
        binary("sumo"), binary("duarouter"), tool("randomTrips.py")
    except SumoNotFound:
        return False
    return True


@cache
def version() -> str:
    """e.g. 'Eclipse SUMO sumo 1.27.1'."""
    out = subprocess.run([binary("sumo"), "--version"], capture_output=True, text=True, check=True)
    return out.stdout.splitlines()[0].strip()


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "SUMO_HOME": str(sumo_home())}
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode:
        tail = "\n".join((result.stderr or result.stdout).splitlines()[-20:])
        raise RuntimeError(f"{Path(args[0]).name} failed ({result.returncode}):\n{tail}")
    return result


def run_tool(relative: str, args: list[str], cwd: Path | None = None) -> None:
    run([sys.executable, str(tool(relative)), *args], cwd=cwd)
