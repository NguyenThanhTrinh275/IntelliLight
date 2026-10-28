"""The measurement scripts import each other as plain modules, as when run from infra/measure/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
