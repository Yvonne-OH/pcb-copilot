#!/usr/bin/env python3
"""Entry point for `python3 -m server`."""

from __future__ import annotations

import argparse
import threading
import webbrowser

from . import __version__
from .app import create_server


def main() -> int:
    parser = argparse.ArgumentParser(description="PCB Copilot — Runnable AI Hardware Workbench")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8787, help="Port (default: 8787)")
    parser.add_argument("--project", default="", help="Initial project directory to scan")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    server = create_server(args.host, args.port, initial_project=args.project)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"\n  PCB Copilot Workbench v{__version__}")
    print(f"  Local URL : {url}")
    print("  Stop      : Ctrl+C\n", flush=True)

    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
