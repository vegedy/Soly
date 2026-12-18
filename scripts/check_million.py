"""Verify one million simulator changes through both Flink jobs in a disposable stack."""

import argparse
import os
import platform
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts.check_energy import submit as submit_energy
from scripts.check_energy import watermark
from scripts.check_pipeline import (
    FAILURES,
    check_services,
    cleanup,
    diagnostics,
    isolated_stack,
    report_failure,
    terminate,
)
from scripts.check_transport import INSTALLATION, checked_job, submit_job, wait_running
from scripts.stack import ROOT, Stack, StackError

CHANGES = 1_000_000
SNAPSHOTS = 8
MINUTES = 1 + CHANGES // 5
DRAIN = 5
TICKS = MINUTES * 6 + DRAIN
EVENTS = CHANGES + SNAPSHOTS + TICKS
ROWS = MINUTES * 6
START = datetime(2026, 1, 1, tzinfo=UTC)
END = START + timedelta(minutes=MINUTES)
START_US = int(START.timestamp()) * 1_000_000
END_US = int(END.timestamp()) * 1_000_000
PROFILE = ROOT / "contracts/v1/examples/sensor-profile.json"


def prepare(directory: Path, seed: int) -> tuple[Path, Path]:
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
    data = directory / "million.jsonl"
    print(
        f"Generating {CHANGES} changes and {SNAPSHOTS} snapshots (seed={seed}).",
        flush=True,
    )
    subprocess.run(
        [
            str(python),
            "-m",
            "soly_simulator",
            "--count",
            str(CHANGES),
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


def replay(stack: Stack, python: Path, data: Path, timeout: float) -> None:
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
            END.isoformat(),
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


def await_results(
    stack: Stack, transport: str, energy: str, evaluation: str, deadline: float
) -> int:
    # Indexed progress probes avoid scanning millions of rows on each poll.
    query = f"""
        SELECT coalesce(max(source_offset), -1) + 1,
            (SELECT coalesce((max(window_start_us) - {START_US}) / 60000000 + 1, 0)
             FROM soly_energy_windows_v1
             WHERE evaluation_id = '{evaluation}' AND installation_id = '{INSTALLATION}'::bytea),
            (SELECT count(*) FROM soly_energy_windows_v1
             WHERE evaluation_id = '{evaluation}' AND installation_id = '{INSTALLATION}'::bytea
               AND window_start_us = {END_US - 60_000_000})
        FROM soly_transport_events WHERE source_topic = '{stack.topic}' AND source_partition = 0;
    """
    progress = "no progress sample"
    while (remaining := deadline - time.monotonic()) > 0:
        checked_job(stack, transport, remaining)
        current = watermark(stack, energy, remaining)
        offset, minute, metrics = map(
            int, stack.sql(query, timeout=min(30, remaining)).split("|")
        )
        progress = (
            f"transport offset+1={offset}/{EVENTS}, last minute={minute}/{MINUTES}, "
            f"final metrics={metrics}/6, energy watermark_ms={current}, target={END_US // 1000}"
        )
        print(progress, flush=True)
        if (
            current is not None
            and current >= END_US // 1000
            and offset >= EVENTS
            and metrics == 6
        ):
            return current
        time.sleep(max(0, min(10, deadline - time.monotonic())))
    raise StackError(f"Timed out waiting for PostgreSQL and Flink: {progress}")


def verify(stack: Stack, evaluation: str, seed: int, deadline: float) -> str:
    def remaining() -> float:
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise StackError("Timed out verifying PostgreSQL results.")
        return seconds

    counts = stack.sql(
        f"""
        SELECT count(*) FILTER (WHERE event_type='measurement' AND measurement_kind='change'),
               count(*) FILTER (WHERE event_type='measurement' AND measurement_kind='snapshot'),
               count(*) FILTER (WHERE event_type='tick'), count(*)
        FROM soly_transport_events WHERE source_topic = '{stack.topic}';
    """,
        timeout=remaining(),
    )
    expected = f"{CHANGES}|{SNAPSHOTS}|{TICKS}|{EVENTS}"
    if counts != expected:
        raise StackError(
            f"{stack.topic} changes|snapshots|ticks|total: expected {expected}, got {counts}"
        )

    # Independent reference: one draw per pair of minutes, in Wh (W / 60).
    rng = Random(seed)
    pairs = "\n".join(
        f"{i}\t{rng.choice((10, 15, 20))}" for i in range((MINUTES + 1) // 2)
    )
    query = (
        (ROOT / "docker/check-million.sql")
        .read_text(encoding="utf-8")
        .format(
            pairs=pairs,
            evaluation=evaluation,
            installation=INSTALLATION,
            start=START_US,
            end=END_US,
        )
    )
    result = stack.sql(query, timeout=remaining())
    if result != f"{ROWS}|0|":
        raise StackError(
            f"{evaluation} expected {ROWS} correct energy rows; rows|errors|example: {result}"
        )
    return (
        f"PostgreSQL changes={CHANGES} snapshots={SNAPSHOTS} ticks={TICKS} "
        f"minutes={MINUTES} metrics=6 rows={ROWS} coverage=100% energy=verified"
    )


def run(stack: Stack, python: Path, data: Path, seed: int, timeout: int) -> str:
    evaluation = f"million-{uuid4().hex}"
    print(f"Topic={stack.topic} evaluation_id={evaluation}", flush=True)
    job: str | None = None

    def track(current: str) -> None:
        nonlocal job
        job = current

    try:
        stack.up()
        for ddl in ("transport-events.sql", "energy-windows-v1.sql"):
            stack.sql((ROOT / "docker" / ddl).read_text(encoding="utf-8"))
        stack.compose("cp", str(PROFILE), "jobmanager:/tmp/million.json")
        job = transport = submit_job(stack, stack.topic, 1)
        wait_running(stack, transport)
        energy = submit_energy(
            stack,
            stack.topic,
            1,
            track,
            evaluation=evaluation,
            start=START.isoformat(),
            end=END.isoformat(),
            profiles=("/tmp/million.json",),
        )
        commit = stack.call(["git", "rev-parse", "HEAD"]).stdout.strip()
        if stack.call(["git", "status", "--porcelain"]).stdout.strip():
            commit += "-dirty"
        engine = stack.call(
            [
                stack.docker,
                "info",
                "--format",
                "{{.ServerVersion}} {{.OSType}}/{{.Architecture}} cpus={{.NCPU}} ram_bytes={{.MemTotal}}",
            ]
        ).stdout.strip()
        print("Starting unpaced replay.", flush=True)
        started = time.monotonic()
        deadline = started + timeout
        replay(stack, python, data, timeout)
        current = await_results(stack, transport, energy, evaluation, deadline)
        proof = verify(stack, evaluation, seed, deadline)
        elapsed = time.monotonic() - started
        if elapsed > timeout:
            raise StackError(f"Verification exceeded {timeout}s.")
        return (
            f"Million check passed: commit={commit} seed={seed} topic={stack.topic} evaluation_id={evaluation}\n"
            f"Host={platform.platform()} Python={platform.python_version()} Docker={engine}\n"
            f"{proof} energy_input_watermark_ms={current} end_ms={END_US // 1000}\n"
            f"Replay start to completed PostgreSQL verification: {elapsed:.3f}s, "
            f"{CHANGES / elapsed:.2f} changes/s"
        )
    except (*FAILURES, KeyboardInterrupt):
        diagnostics(stack, job)
        raise
    finally:
        cleanup(stack)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--timeout",
        type=int,
        default=3600,
        help="seconds from replay start through verification (default: %(default)s)",
    )
    args = parser.parse_args(arguments)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    signal.signal(signal.SIGTERM, terminate)
    try:
        with TemporaryDirectory(prefix="soly-million-") as directory:
            python, data = prepare(Path(directory), args.seed)
            report = run(isolated_stack(), python, data, args.seed, args.timeout)
        print(report, flush=True)
        return 0
    except (*FAILURES, KeyboardInterrupt) as error:
        return report_failure(error)
