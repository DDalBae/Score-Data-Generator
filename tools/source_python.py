"""Run this checkout's source with the current shared interpreter.

Example: <shared-python> tools/source_python.py -m score_data_generator.cli.main --help
Only the child process receives the source path; no environment is installed.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("--help", "-h") or not argv[0].startswith("-"):
        argv = ["-m", "score_data_generator.cli.main", *(argv or ["--help"])]
    repository = Path(__file__).resolve().parents[1]
    environment = {**os.environ, "PYTHONPATH": str(repository / "src"),
        "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, *argv], cwd=repository,
        env=environment, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
