"""CLI entrypoint for Ethiroli ML Engine."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from . import __version__
from .registry import redirect_stdout_to_stderr
from .server import serve


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ethiroli_engine", description="Ethiroli sovereign local ML engine")
    sub = parser.add_subparsers(dest="command", required=True)

    serve_p = sub.add_parser("serve", help="Run NDJSON RPC server on stdin/stdout")
    serve_p.add_argument("--data-dir", type=Path, required=True, help="Path to Ethiroli data directory")
    serve_p.add_argument("--runtime", type=Path, default=None, help="Path to runtime.toml")

    sub.add_parser("version", help="Print engine version")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "version":
        print(__version__)
        return 0

    writer = redirect_stdout_to_stderr()
    code = asyncio.run(serve(args.data_dir, args.runtime, writer))
    os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
