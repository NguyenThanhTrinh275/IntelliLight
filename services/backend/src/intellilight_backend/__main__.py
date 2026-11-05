"""Backend CLI (milestone 11, D-046).

    python -m intellilight_backend serve --port 8080
    python -m intellilight_backend init-db
    python -m intellilight_backend serve-demo --port 8080

The lake root comes from INTELLILIGHT_LAKE_URL, the map from INTELLILIGHT_MAP (default dbp), the
password of changes from BACKEND_PASSWORD and Postgres from the PG* variables, all set from
Secrets (invariant 10). In a pod, the service account's token reaches the Kubernetes API.
`init-db` creates the web tables and overrides, for an init container. `serve-demo` runs the API
over made-up data in memory (`make ui-dev`): no Postgres, no cluster, password `dev`.
"""

from __future__ import annotations

import argparse
import os
import sys

from intellilight_core.storage import lake_root_from_env

from .kube import Kube
from .store import PostgresStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_backend")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the API")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8080)
    sub.add_parser("init-db", help="create the web tables and overrides")
    demo = sub.add_parser("serve-demo", help="run the API over made-up data, for the web")
    demo.add_argument("--host", default="127.0.0.1")
    demo.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)
    if args.command == "serve-demo":
        import uvicorn

        from .demo import demo_app

        app = demo_app(lake_root_from_env(), os.environ.get("INTELLILIGHT_MAP", "dbp"))
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return 0
    store = PostgresStore()
    if args.command == "init-db":
        store.create_tables()
        return 0
    import uvicorn

    from .app import create_app

    kube = Kube.in_cluster() if os.environ.get("KUBERNETES_SERVICE_HOST") else None
    app = create_app(store, kube, lake_root_from_env(), os.environ.get("INTELLILIGHT_MAP", "dbp"),
                     os.environ.get("BACKEND_PASSWORD") or None)  # fmt: skip
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
