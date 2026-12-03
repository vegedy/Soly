"""Verify the submitted transport job against an isolated, running Compose stack."""

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
from typing import Any
from urllib.request import urlopen
from uuid import uuid4

from scripts.stack import ROOT, Stack, StackError

INSTALLATION = "demo_001"
BASE = {"schema_version": 1, "installation_id": INSTALLATION}
TICK = {**BASE, "event_type": "tick", "ts": "2026-10-06T11:00:00.000000Z"}
SNAPSHOT = {
    **BASE,
    "event_type": "measurement",
    "entity_id": "sensor.demo_pv",
    "state": "2.629",
    "ts": "2026-10-06T10:59:57.918502Z",
    "measurement_kind": "snapshot",
    "valid_from": "2026-10-06T11:00:00.000000Z",
}
GRID = {
    **BASE,
    "event_type": "measurement",
    "entity_id": "sensor.demo_grid",
    "state": "-0.0100",
    "ts": "2026-10-06T11:00:10.000000Z",
    "measurement_kind": "change",
}
REPLAY = [
    SNAPSHOT,
    TICK,
    GRID,
    {**TICK, "ts": GRID["ts"]},
    {
        **GRID,
        "ts": "2026-10-06T11:00:10.000001Z",
        "entity_id": "sensor.demo_soc_1",
        "state": "unknown",
    },
    {**TICK, "ts": "2026-10-06T11:00:20.000000Z"},
    {**TICK, "ts": "2026-10-06T11:00:30.000000Z"},
]
PRECISE = {
    **SNAPSHOT,
    "state": " \x00Grüße\n",
    "ts": "2026-10-06T11:00:40.123455Z",
    "valid_from": "2026-10-06T11:00:40.123456Z",
}


def wire(event: dict[str, Any]) -> bytes:
    return json.dumps(event).encode("utf-8")


def send_probes(broker: str, topic: str) -> list[str]:
    # This script runs with the Ingestion interpreter and its locked Kafka client.
    producer = import_module("confluent_kafka").Producer(
        {"bootstrap.servers": broker, "enable.idempotence": True}
    )
    key = INSTALLATION.encode()
    negatives = [
        (None, wire(TICK), "KEY_REQUIRED", "/installation_id"),
        (b"wrong", wire(TICK), "KEY_MISMATCH", "/installation_id"),
        (b"\xff", wire(TICK), "KEY_UTF8", "/installation_id"),
        (key, wire({**TICK, "schema_version": 2}), "SCHEMA_VERSION", "/schema_version"),
        (key, wire({**TICK, "state": "private-canary"}), "UNEXPECTED_FIELD", "/"),
        (
            key,
            wire({**TICK, "ts": "2026-10-06T11:00:10.000001Z"}),
            "TICK_GRID",
            "/ts",
        ),
        (
            key,
            wire({**SNAPSHOT, "valid_from": "2026-10-06T10:00:00.000000Z"}),
            "SNAPSHOT_BOUNDARY",
            "/valid_from",
        ),
        (key, None, "PAYLOAD_REQUIRED", "/"),
        (key, b"\xff", "PAYLOAD_UTF8", "/"),
    ]
    offsets: list[int] = []

    def delivered(error: object, message: Any) -> None:
        if error is not None:
            raise StackError(f"Kafka probe delivery failed: {error}")
        offsets.append(message.offset())

    for record_key, payload, _, _ in negatives:
        producer.produce(
            topic, key=record_key, value=payload, partition=0, on_delivery=delivered
        )
    producer.produce(
        topic, key=key, value=wire(PRECISE), partition=0, on_delivery=delivered
    )
    if producer.flush(30) or offsets != list(
        range(len(REPLAY), len(REPLAY) + len(negatives) + 1)
    ):
        raise StackError(f"Unexpected Kafka probe offsets: {offsets}")
    return [
        f"SOLY_TRANSPORT_REJECT code={code} topic={topic} partition=0 offset={offset} field={field}"
        for offset, (_, _, code, field) in zip(offsets[:-1], negatives, strict=True)
    ]


def replay(stack: Stack, broker: str, topic: str) -> None:
    ingestion = ROOT / "ingestion"
    result = stack.call(
        [
            sys.executable,
            "-m",
            "soly_ingestion.replay",
            "--input",
            str(ingestion / "examples/replay/events.jsonl"),
            "--metadata",
            str(ingestion / "examples/replay/metadata.json"),
            "--profile",
            str(ingestion / "contracts/v1/examples/sensor-profile.json"),
            "--installation-id",
            INSTALLATION,
            "--broker",
            broker,
            "--topic",
            topic,
            "--start",
            "2026-10-06T11:00:00Z",
            "--end",
            "2026-10-06T11:00:20Z",
            "--speed",
            "0",
            "--drain-ticks",
            "2",
        ],
        timeout=60,
    )
    if "queued=7 confirmed=7 failed=0 pending=0" not in result.stdout:
        raise StackError(f"Unexpected replay result: {result.stdout}")


def wait_for(predicate: Callable[[], bool], description: str, timeout: int) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise StackError(f"Timed out waiting for {description}.")
        time.sleep(1)


def job_state(stack: Stack, job_id: str) -> str:
    port = int(stack.config["services"]["jobmanager"]["ports"][0]["published"])
    with urlopen(f"http://127.0.0.1:{port}/jobs/{job_id}", timeout=5) as response:
        return str(json.load(response)["state"])


@contextmanager
def submitted_job(stack: Stack, topic: str, run: int) -> Iterator[str]:
    output = stack.compose(
        "exec",
        "-T",
        "jobmanager",
        "/opt/flink/bin/flink",
        "run",
        "--detached",
        "--python",
        "/opt/soly/submit_transport_job.py",
        "--topic",
        topic,
        "--group-id",
        f"{topic}-{run}",
    ).stdout
    match = re.search(r"JobID ([0-9a-f]{32})", output)
    if match is None:
        raise StackError("Flink did not report a submitted job ID.")
    job_id = match[1]
    print(f"Flink run {run} submitted with JobID {job_id}", flush=True)
    try:
        yield job_id
    finally:
        if job_state(stack, job_id) not in {"FAILED", "CANCELED", "FINISHED"}:
            stack.compose(
                "exec", "-T", "jobmanager", "/opt/flink/bin/flink", "cancel", job_id
            )
            wait_for(
                lambda: job_state(stack, job_id) == "CANCELED",
                "Flink cancellation",
                stack.timeout,
            )


def expected_row(topic: str, offset: int, event: dict[str, Any]) -> list[object]:
    return [
        topic,
        0,
        offset,
        event["schema_version"],
        event["event_type"],
        event["installation_id"].encode().hex(),
        event["ts"],
        event["entity_id"].encode().hex() if "entity_id" in event else None,
        event["state"].encode().hex() if "state" in event else None,
        event.get("measurement_kind"),
        event.get("valid_from"),
    ]


def check_run(
    stack: Stack,
    job_id: str,
    topic: str,
    rows: list[list[object]],
    diagnoses: list[str],
    run: int,
) -> None:
    def ready() -> bool:
        state = job_state(stack, job_id)
        if state in {"FAILING", "FAILED", "RESTARTING", "CANCELED", "FINISHED"}:
            raise StackError(f"Flink job {job_id} unexpectedly entered {state}.")
        count = stack.sql(
            f"SELECT count(*) FROM soly_transport_events WHERE source_topic = '{topic}';"
        )
        return state == "RUNNING" and int(count) >= len(rows)

    wait_for(ready, f"PostgreSQL rows written by Flink run {run}", stack.timeout)
    actual = [
        json.loads(row)
        for row in stack.sql(f"""
        SELECT json_build_array(source_topic, source_partition, source_offset,
            schema_version, event_type, encode(installation_id, 'hex'), ts,
            encode(entity_id, 'hex'), encode(raw_state, 'hex'), measurement_kind, valid_from)
        FROM soly_transport_events WHERE source_topic = '{topic}' ORDER BY source_offset;
    """).splitlines()
    ]
    if actual != rows:
        raise StackError(f"Run {run}: PostgreSQL rows differ from expected: {actual}")

    def diagnosed() -> bool:
        output = stack.compose("logs", "--no-color", "taskmanager").stdout
        if "private-canary" in output:
            raise StackError("TaskManager logs contained a rejected payload value.")
        return all(output.count(diagnosis) >= run for diagnosis in diagnoses)

    wait_for(diagnosed, f"rejection diagnostics for run {run}", stack.timeout)
    print(
        f"Run {run}: verified {len(rows)} exact rows and {len(diagnoses)} rejection diagnostics.",
        flush=True,
    )


def validate(stack: Stack) -> None:
    topic = f"soly21-transport-{uuid4().hex}"
    broker = (
        f"localhost:{int(stack.config['services']['kafka']['ports'][0]['published'])}"
    )
    stack.sql((ROOT / "docker/transport-events.sql").read_text(encoding="utf-8"))
    stack.kafka(
        "kafka-topics",
        "--create",
        "--topic",
        topic,
        "--partitions",
        "1",
        "--replication-factor",
        "1",
    )
    replay(stack, broker, topic)
    diagnoses = send_probes(broker, topic)
    precise_offset = len(REPLAY) + len(diagnoses)
    first_rows = [
        expected_row(topic, offset, event) for offset, event in enumerate(REPLAY)
    ]
    first_rows.append(expected_row(topic, precise_offset, PRECISE))
    with submitted_job(stack, topic, 1) as first:
        check_run(stack, first, topic, first_rows, diagnoses, 1)
    replay(stack, broker, topic)
    extra_rows = [
        expected_row(topic, offset, event)
        for offset, event in enumerate(REPLAY, precise_offset + 1)
    ]
    with submitted_job(stack, topic, 2) as second:
        check_run(stack, second, topic, first_rows + extra_rows, diagnoses, 2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.example")
    args = parser.parse_args()
    try:
        validate(Stack(args.env_file, args.project_name))
    except (StackError, subprocess.SubprocessError, OSError) as error:
        sys.exit(f"Transport verification failed: {error}")


if __name__ == "__main__":
    main()
