"""Explicit diagnostics and the command-only VS Code bridge."""

import argparse
import json
import os
from pathlib import Path
import sys

from .store import Store
from .bridge import emit, execute


def main():
    parser = argparse.ArgumentParser(description="CP Log local problem log")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    default_base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    parser.add_argument("--data-dir", type=Path, default=default_base / "CPLog")
    parser.add_argument("--owner-pipe", action="store_true", help="Stop the local page when its VS Code owner closes")
    parser.add_argument("command", choices=["stats", "bridge", "serve", "export"])
    args = parser.parse_args()
    try:
        if args.command == "bridge":
            payload = sys.stdin.buffer.read(65537)
            if len(payload) > 65536:
                raise ValueError("Command is too large")
            emit(execute(json.loads(payload), args.workspace, args.data_dir))
        else:
            store = Store(args.data_dir / "log.sqlite", args.workspace)
            if args.command == "serve":
                from .web import serve
                serve(store, owner_pipe=sys.stdin.buffer if args.owner_pipe else None)
            elif args.command == "export":
                from .excel import refresh_export
                result = refresh_export(store, force=True)
                emit(result)
                if result["export_pending"]:
                    return 1
            else:
                emit(store.stats())
    except (ValueError, KeyError, OSError, RuntimeError) as error:
        emit({"error": str(error)})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
