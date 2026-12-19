"""Generate and replay a bounded simulator dataset in a temporary environment."""

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from scripts.check_pipeline import check_services
from scripts.check_transport import INSTALLATION
from scripts.stack import ROOT, Stack, StackError

START = datetime(2026, 1, 1, tzinfo=UTC)
PROFILE = ROOT / "contracts/v1/examples/sensor-profile.json"
SNAPSHOTS = 8
DRAIN = 5


def prepare(directory: Path, seed: int, changes: int) -> tuple[Path, Path]:
    if sys.version_info[:2] != (3, 12):
        raise StackError(
            "Python 3.12.x is required. Set SOLY_PYTHON to its executable path."
        )
    check_services("simulator", "ingestion")
    # Keep a Windows checkout's service environments usable when running in WSL.
    env = directory / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(env)], check=True, timeout=120)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--require-hashes",
            "--only-binary=:all:",
            "-r",
            str(ROOT / "ingestion/requirements/runtime.txt"),
        ],
        check=True,
        timeout=300,
    )
    data = directory / "measurements.jsonl"
    print(
        f"Generating {changes} changes and {SNAPSHOTS} snapshots (seed={seed}).",
        flush=True,
    )
    subprocess.run(
        [
            str(python),
            "-m",
            "soly_simulator",
            "--count",
            str(changes),
            "--seed",
            str(seed),
            "--output",
            str(data),
        ],
        cwd=ROOT / "simulator/src",
        check=True,
        timeout=300,
    )
    return python, data


def replay(
    stack: Stack, python: Path, data: Path, timeout: float, end: datetime
) -> None:
    subprocess.run(
        [
            str(python),
            "-m",
            "soly_ingestion.replay",
            "--input",
            str(data),
            "--profile",
            str(PROFILE),
            "--installation-id",
            INSTALLATION,
            "--broker",
            f"localhost:{stack.env['SOLY_KAFKA_PORT']}",
            "--topic",
            stack.topic,
            "--start",
            START.isoformat(),
            "--end",
            end.isoformat(),
            "--speed",
            "0",
            "--drain-ticks",
            str(DRAIN),
            "--timeout",
            "60",
        ],
        cwd=ROOT / "ingestion/src",
        check=True,
        timeout=timeout,
    )
