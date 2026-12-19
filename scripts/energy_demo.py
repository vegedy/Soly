"""Run a three-minute PV example and open psql in its disposable stack."""

import argparse
import signal
import subprocess
import sys
from datetime import timedelta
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
from scripts.simulator_replay import PROFILE, START, prepare, replay
from scripts.stack import ROOT, Stack, StackError

END = START + timedelta(minutes=3)
EVALUATION = "soly-demo"
# One row per UTC minute. Last column counts complete energy values, including zeros.
EXPECTED = (
    "demo_001|2026-01-01 00:00:00|10|0|30|0|20|0|6",
    "demo_001|2026-01-01 00:01:00|10|20|0|30|0|20|6",
    "demo_001|2026-01-01 00:02:00|10|0|20|0|10|0|6",
)


def verify(stack: Stack) -> None:
    query = (ROOT / "sql/minutes.sql").read_text(encoding="utf-8")
    rows = stack.sql(f"\\set evaluation_id {EVALUATION}\n{query}").splitlines()
    if tuple(rows) != EXPECTED:
        raise StackError(f"Unexpected minute totals or incomplete coverage: {rows!r}")
    print("UTC    House   PV   Import   Export   Charge   Discharge  (Wh)")
    for row in rows:
        _, minute, house, pv, grid_in, grid_out, charge, discharge, _ = row.split("|")
        print(
            f"{minute[11:16]}  {house:>5}  {pv:>3}  {grid_in:>7}  {grid_out:>7}"
            f"  {charge:>7}  {discharge:>10}"
        )
    print("Verified 18 complete values for demo_001 on 2026-01-01 UTC.")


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
        replay(stack, python, data, 120, END)

        def ready(remaining: float) -> bool:
            current = watermark(stack, energy, remaining)
            if current is None or current < int(END.timestamp() * 1000):
                return False
            count = stack.sql(
                "SELECT count(*) FROM soly_energy_windows_v1 "
                f"WHERE evaluation_id = '{EVALUATION}';",
                timeout=remaining,
            )
            return int(count) >= 18

        wait_for(ready, "three complete UTC minutes in PostgreSQL", stack.timeout)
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
            python, data = prepare(Path(directory), seed=42, changes=10)
            stack = isolated_stack()
            try:
                run(stack, python, data)
            finally:
                cleanup(stack)
    except (*FAILURES, KeyboardInterrupt) as error:
        return report_failure(error)
    return 0
