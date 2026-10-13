"""Golden contract files shipped with intellilight_core.

Regenerate with `make contracts` after changing a contract, then commit the JSON files.
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any


def load_contract(name: str) -> Any:
    return json.loads(resources.files(__name__).joinpath(name).read_text(encoding="utf-8"))
