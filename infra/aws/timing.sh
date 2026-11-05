#!/usr/bin/env bash
# timing.sh <file.json> <name> <seconds>: record how long a make target took, for the report.
set -euo pipefail
FILE=${1:?usage: timing.sh <file.json> <name> <seconds>}
mkdir -p "$(dirname "$FILE")"
python3 - "$FILE" "$2" "$3" <<'EOF'
import json, sys
from pathlib import Path
path, name, seconds = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3])
timings = json.loads(path.read_text()) if path.exists() else {}
timings[name] = seconds
path.write_text(json.dumps(timings, indent=2) + "\n")
EOF
