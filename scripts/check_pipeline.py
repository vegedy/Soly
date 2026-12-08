"""Run the JSONL-to-PostgreSQL pipeline in a disposable Compose project."""

import argparse
import os
import signal
import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from types import FrameType
from urllib.request import urlopen
from uuid import uuid4

from scripts.check_energy import check_energy
from scripts.check_transport import (
    UNEXPECTED_STATES,
    cancel_job,
    check_run,
    flink_url,
    job_details,
    publish_fixture,
    submit_job,
    wait_for,
)
from scripts.stack import ROOT, Stack, StackError

FAILURES = (StackError, subprocess.SubprocessError, OSError, ValueError, KeyError)


def ingestion_python() -> Path:
    ingestion = ROOT / "ingestion"
    submodules = subprocess.check_output(
        ["git", "submodule", "status", "--recursive"], cwd=ROOT, text=True
    ).splitlines()
    if not submodules or any(line[0] != " " for line in submodules):
        raise StackError(
            "Check out the pinned submodules: git submodule update --init --recursive."
        )
    if subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=ingestion, text=True
    ).strip():
        raise StackError(
            "Ingestion has local changes. Use a clean, pinned service checkout."
        )
    subprocess.run(
        [sys.executable, str(ingestion / "scripts/dev.py"), "setup"], check=True
    )
    return (
        ingestion
        / ".venv"
        / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )


def isolated_stack() -> Stack:
    project = f"soly-pipeline-{uuid4().hex}"
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("COMPOSE_", "SOLY_"))
    }
    with ExitStack() as reservations:
        for service in ("KAFKA", "POSTGRES", "FLINK"):
            listener = reservations.enter_context(socket.socket())
            listener.bind(("127.0.0.1", 0))
            env[f"SOLY_{service}_PORT"] = str(listener.getsockname()[1])
        env["SOLY_KAFKA_TOPIC"] = project
        env["SOLY_TASK_SLOTS"] = "3"
        return Stack(ROOT / ".env.example", project, env=env)


def diagnostics(stack: Stack, job_id: str | None) -> None:
    print(f"Diagnostics for {stack.project}", file=sys.stderr, flush=True)
    for arguments in (("ps", "--all"), ("logs", "--no-color", "--tail", "100")):
        try:
            result = stack.compose(*arguments, timeout=10)
            print(result.stdout.replace(stack.password, "<redacted>"), file=sys.stderr)
        except FAILURES as error:
            print(f"Could not collect Compose {arguments[0]}: {error}", file=sys.stderr)
    if job_id is not None:
        for path in (f"/jobs/{job_id}", f"/jobs/{job_id}/exceptions"):
            try:
                with urlopen(f"{flink_url(stack)}{path}", timeout=5) as response:
                    report = response.read(32768).decode("utf-8", errors="replace")
                print(
                    f"Flink {path}: {report.replace(stack.password, '<redacted>')}",
                    file=sys.stderr,
                )
            except OSError as error:
                print(f"Could not collect Flink {path}: {error}", file=sys.stderr)


def cleanup(stack: Stack) -> None:
    stack.compose("down", "--volumes", "--timeout", "5", stream=True, timeout=60)
    image = f"{stack.project}-processing:local-stack"
    if stack.call(
        [stack.docker, "image", "ls", "--quiet", image], timeout=15
    ).stdout.strip():
        stack.call([stack.docker, "image", "rm", image], timeout=30)
    print(f"Removed isolated Compose project {stack.project}.", flush=True)


def report_failure(error: BaseException) -> int:
    interrupted = isinstance(error, KeyboardInterrupt)
    detail = "interrupted" if interrupted else str(error) or type(error).__name__
    print(f"Pipeline verification failed: {detail}", file=sys.stderr, flush=True)
    return 130 if interrupted else 1


def run_pipeline(interrupt_processing: bool) -> int:
    stack = isolated_stack()
    job_id: str | None = None
    result = 0

    def track_job(current: str) -> None:
        nonlocal job_id
        job_id = current

    print(f"Pipeline project: {stack.project}", flush=True)
    try:
        stack.up()
        stack.sql((ROOT / "docker/transport-events.sql").read_text(encoding="utf-8"))
        job_id = submit_job(stack, stack.topic, 1)

        def running(remaining: float) -> bool:
            assert job_id is not None
            details = job_details(stack, job_id, min(5, remaining))
            state = details["state"]
            if state in UNEXPECTED_STATES:
                raise StackError(f"Flink job {job_id} unexpectedly entered {state}.")
            return bool(
                state == "RUNNING"
                and details["vertices"]
                and all(vertex["status"] == "RUNNING" for vertex in details["vertices"])
            )

        wait_for(running, f"all vertices of Flink job {job_id} to run", stack.timeout)
        if interrupt_processing:
            print(f"Canceling running Flink job {job_id} before replay.", flush=True)
            cancel_job(stack, job_id)
        port = stack.env["SOLY_KAFKA_PORT"]
        rows, diagnoses = publish_fixture(stack, f"localhost:{port}", stack.topic)
        check_run(stack, job_id, stack.topic, rows, diagnoses, 1, isolated=True)
        if interrupt_processing:
            raise StackError("Pipeline succeeded after the deliberate interruption.")
        cancel_job(stack, job_id)
        check_energy(stack, f"localhost:{port}", track_job)
        print(
            "Pipeline passed: JSONL → Ingestion → Kafka → Flink → PostgreSQL.",
            flush=True,
        )
    except (*FAILURES, KeyboardInterrupt) as error:
        result = report_failure(error)
        diagnostics(stack, job_id)
    finally:
        try:
            cleanup(stack)
        except FAILURES as error:
            print(
                f"Could not remove isolated project {stack.project}: {error}",
                file=sys.stderr,
            )
            result = 1
    return result


def terminate(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def main(arguments: list[str] | None = None, *, bootstrap: bool = True) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interrupt-processing",
        action="store_true",
        help="cancel the running Flink job before replay and demonstrate the failure diagnostics",
    )
    args = parser.parse_args(arguments)
    signal.signal(signal.SIGTERM, terminate)
    try:
        if not bootstrap:
            return run_pipeline(args.interrupt_processing)
        python = ingestion_python()
        command = [str(python), "-m", "scripts.check_pipeline"]
        if args.interrupt_processing:
            command.append("--interrupt-processing")
        # Replace the wrapper on POSIX so cancellation reaches the process owning Docker resources.
        if os.name != "nt":
            os.chdir(ROOT)
            os.execv(python, command)
        return subprocess.run(command, cwd=ROOT, check=False).returncode
    except (*FAILURES, KeyboardInterrupt) as error:
        return report_failure(error)


if __name__ == "__main__":
    sys.exit(main(bootstrap=False))
