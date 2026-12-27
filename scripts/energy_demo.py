"""Run the day and night PV demo and open psql in its disposable stack."""

import argparse
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.check_energy import submit, watermark
from scripts.check_pipeline import (
    FAILURES,
    cleanup,
    diagnostics,
    isolated_stack,
    report_failure,
    terminate,
)
from scripts.check_transport import wait_for
from scripts.simulator_replay import PROFILE, prepare_dataset, replay
from scripts.stack import ROOT, Stack, StackError

START = datetime(2026, 8, 21, 10, tzinfo=UTC)
EVENING = datetime(2026, 8, 21, 20, tzinfo=UTC)
END = EVENING + timedelta(minutes=1)
EVALUATION = "soly-demo"
MINUTE_STARTS = f"{START.isoformat()},{EVENING.isoformat()}"
# One row per UTC minute. Last column counts complete energy values, including zeros.
EXPECTED = (
    "demo_001|2026-08-21 10:00:00|10|60|0|10|40|0|6",
    "demo_001|2026-08-21 20:00:00|10|0|0|0|0|10|6",
)
# The same order as the energy columns in minutes.sql.
METRICS = (
    "house",
    "pv",
    "grid_import",
    "grid_export",
    "battery_charge",
    "battery_discharge",
)


def demo_query(stack: Stack, name: str) -> list[str]:
    query = (ROOT / "sql" / name).read_text(encoding="utf-8")
    return stack.sql(
        f"\\set evaluation_id {EVALUATION}\n\\set minute_starts {MINUTE_STARTS}\n{query}"
    ).splitlines()


def verify(stack: Stack) -> None:
    rows = demo_query(stack, "minutes.sql")
    if tuple(rows) != EXPECTED:
        raise StackError(f"Unexpected minute totals or incomplete coverage: {rows!r}")

    expected_coverage = []
    for row in EXPECTED:
        installation, minute, *energies, _ = row.split("|")
        for metric, energy in sorted(zip(METRICS, energies, strict=True)):
            expected_coverage.append(
                f"{installation}|{minute}|{metric}|{energy}|{energy}|f|60|0|0|0|[]"
            )
    coverage = demo_query(stack, "coverage.sql")
    if coverage != expected_coverage:
        raise StackError(f"Unexpected minute coverage: {coverage!r}")
    print("UTC    House   PV   Import   Export   Charge   Discharge  (Wh)")
    for row in rows:
        _, minute, house, pv, grid_in, grid_out, charge, discharge, _ = row.split("|")
        print(
            f"{minute[11:16]}  {house:>5}  {pv:>3}  {grid_in:>7}  {grid_out:>7}"
            f"  {charge:>7}  {discharge:>10}"
        )
    print(f"Verified {len(coverage)} complete values with 60 valid seconds each.")


def session(stack: Stack) -> None:
    for name in ("minutes.sql", "coverage.sql"):
        stack.compose("cp", str(ROOT / "sql" / name), f"postgres:/tmp/{name}")
    print(
        f"Evaluation: {EVALUATION}\n"
        "Run:  \\i /tmp/minutes.sql    or    \\i /tmp/coverage.sql\n"
        "Exit: \\q stops this demo and removes its temporary data.",
        flush=True,
    )
    # Inherit the terminal without the timeout used for infrastructure commands.
    tty = sys.stdin.isatty() and sys.stdout.isatty()
    subprocess.run(
        [
            *stack.base,
            "exec",
            *([] if tty else ["-T"]),
            "postgres",
            "sh",
            "-c",
            'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -h 127.0.0.1 '
            '-U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"',
            "sh",
            "-v",
            f"evaluation_id={EVALUATION}",
            "-v",
            f"minute_starts={MINUTE_STARTS}",
            "-P",
            "null=NULL",
            "-P",
            "pager=off",
            *([] if tty else ["-v", "ON_ERROR_STOP=1"]),
        ],
        env=stack.env,
        cwd=ROOT,
        check=True,
    )


def run(stack: Stack, python: Path, data: Path) -> None:
    job = None

    def track(job_id: str) -> None:
        nonlocal job
        job = job_id

    print(f"Temporary demo project: {stack.project}", flush=True)
    try:
        stack.up()
        stack.sql((ROOT / "docker/energy-windows-v1.sql").read_text(encoding="utf-8"))
        stack.compose("cp", str(PROFILE), "jobmanager:/tmp/demo.json")
        energy = submit(
            stack,
            stack.topic,
            1,
            track,
            evaluation=EVALUATION,
            start=START.isoformat(),
            end=END.isoformat(),
            profiles=("/tmp/demo.json",),
        )
        replay(stack, python, data, 120, END, start=START)

        def ready(remaining: float) -> bool:
            current = watermark(stack, energy, remaining)
            if current is None or current < int(END.timestamp() * 1000):
                return False
            count = stack.sql(
                "SELECT count(*) FROM soly_energy_windows_v1 "
                f"WHERE evaluation_id = '{EVALUATION}' "
                f"AND window_start_us IN ({int(START.timestamp()) * 1_000_000}, "
                f"{int(EVENING.timestamp()) * 1_000_000});",
                timeout=remaining,
            )
            return int(count) >= len(EXPECTED) * len(METRICS)

        wait_for(ready, "the two demo minutes in PostgreSQL", stack.timeout)
        verify(stack)
    except FAILURES:
        diagnostics(stack, job)
        raise
    session(stack)


def main(arguments: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(arguments)
    signal.signal(signal.SIGTERM, terminate)
    try:
        with TemporaryDirectory(prefix="soly-demo-") as directory:
            python, data = prepare_dataset(
                Path(directory),
                ["--scenario", "day-night"],
                "Generating the day and night demo.",
            )
            stack = isolated_stack()
            try:
                run(stack, python, data)
            finally:
                cleanup(stack)
    except (*FAILURES, KeyboardInterrupt) as error:
        return report_failure(error)
    return 0
