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

from scripts.stack import KAFKA_HOST, ROOT, Stack, StackError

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
TERMINAL_STATES = {"FAILED", "CANCELED", "FINISHED", "SUSPENDED"}
UNEXPECTED_STATES = TERMINAL_STATES | {"FAILING", "CANCELLING", "RESTARTING"}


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


def wait_for(
    predicate: Callable[[float], bool], description: str, timeout: int
) -> None:
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        if predicate(remaining):
            return
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    raise StackError(f"Timed out waiting for {description}.")


def flink_url(stack: Stack) -> str:
    port = int(stack.config["services"]["jobmanager"]["ports"][0]["published"])
    return f"http://127.0.0.1:{port}"


def job_details(stack: Stack, job_id: str, timeout: float = 5) -> dict[str, Any]:
    with urlopen(f"{flink_url(stack)}/jobs/{job_id}", timeout=timeout) as response:
        details: dict[str, Any] = json.load(response)
        return details


def checked_job(stack: Stack, job: str, remaining: float) -> dict[str, Any]:
    details = job_details(stack, job, min(5, remaining))
    if details["state"] in UNEXPECTED_STATES:
        raise StackError(f"Flink job {job} unexpectedly entered {details['state']}.")
    return details


def wait_running(stack: Stack, job: str) -> None:
    def running(remaining: float) -> bool:
        details = checked_job(stack, job, remaining)
        return bool(
            details["state"] == "RUNNING"
            and details["vertices"]
            and all(item["status"] == "RUNNING" for item in details["vertices"])
        )

    wait_for(running, f"all vertices of Flink job {job} to run", stack.timeout)


def submit_job(stack: Stack, topic: str, run: int) -> str:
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
    return job_id


def cancel_job(stack: Stack, job_id: str) -> None:
    if job_details(stack, job_id)["state"] not in TERMINAL_STATES:
        stack.compose(
            "exec",
            "-T",
            "jobmanager",
            "/opt/flink/bin/flink",
            "cancel",
            job_id,
            timeout=30,
        )
        wait_for(
            lambda remaining: (
                job_details(stack, job_id, min(5, remaining))["state"] == "CANCELED"
            ),
            "Flink cancellation",
            stack.timeout,
        )


@contextmanager
def submitted_job(stack: Stack, topic: str, run: int) -> Iterator[str]:
    job_id = submit_job(stack, topic, run)
    try:
        yield job_id
    finally:
        cancel_job(stack, job_id)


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
    *,
    isolated: bool = False,
) -> None:
    expected = {tuple(row[:3]): row for row in rows}
    missing = set(expected)
    # The owned database must contain exactly the expected rows across all topics.
    scope = "" if isolated else f"WHERE source_topic = '{topic}'"

    def ready(remaining: float) -> bool:
        state = checked_job(stack, job_id, remaining)["state"]
        sql = f"""
            SELECT json_build_array(source_topic, source_partition, source_offset,
                schema_version, event_type, encode(installation_id, 'hex'), ts,
                encode(entity_id, 'hex'), encode(raw_state, 'hex'), measurement_kind, valid_from)
            FROM soly_transport_events {scope};
        """
        actual = set()
        for line in stack.sql(sql, timeout=min(remaining, 10)).splitlines():
            row = json.loads(line)
            position = tuple(row[:3])
            if position not in expected or position in actual:
                raise StackError(f"Run {run}: unexpected PostgreSQL row: {row!r}")
            if row != expected[position]:
                raise StackError(
                    f"Run {run}: incorrect PostgreSQL row: {row!r}; "
                    f"expected {expected[position]!r}"
                )
            actual.add(position)
        missing.clear()
        missing.update(expected.keys() - actual)
        return state == "RUNNING" and not missing

    def diagnosed(remaining: float) -> bool:
        output = stack.compose(
            "logs", "--no-color", "taskmanager", timeout=remaining
        ).stdout
        if "private-canary" in output:
            raise StackError("TaskManager logs contained a rejected payload value.")
        return all(output.count(diagnosis) >= run for diagnosis in diagnoses)

    def complete(remaining: float) -> bool:
        return ready(remaining / 2) and diagnosed(remaining / 2)

    try:
        wait_for(
            complete,
            f"exact PostgreSQL rows and diagnostics for run {run}",
            stack.timeout,
        )
    except StackError:
        if missing:
            print(
                f"Unverified PostgreSQL positions: {sorted(missing)!r}", file=sys.stderr
            )
        raise
    print(
        f"Run {run}: verified {len(rows)} exact rows and {len(diagnoses)} rejection diagnostics.",
        flush=True,
    )


def validate(stack: Stack) -> None:
    topic = f"soly21-transport-{uuid4().hex}"
    port = int(stack.config["services"]["kafka"]["ports"][0]["published"])
    broker = f"{KAFKA_HOST}:{port}"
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
    first_rows, diagnoses = publish_fixture(stack, broker, topic)
    precise_offset = len(REPLAY) + len(diagnoses)
    with submitted_job(stack, topic, 1) as first:
        check_run(stack, first, topic, first_rows, diagnoses, 1)
    replay(stack, broker, topic)
    extra_rows = [
        expected_row(topic, offset, event)
        for offset, event in enumerate(REPLAY, precise_offset + 1)
    ]
    with submitted_job(stack, topic, 2) as second:
        check_run(stack, second, topic, first_rows + extra_rows, diagnoses, 2)


def check_kafka_replay(broker: str, topic: str, timeout: int) -> None:
    kafka = import_module("confluent_kafka")
    consumer = kafka.Consumer(
        {
            "bootstrap.servers": broker,
            "group.id": f"{topic}-verification",
            "enable.auto.commit": False,
            "enable.partition.eof": True,
            "allow.auto.create.topics": False,
        }
    )
    offset = 0
    key = INSTALLATION.encode()
    try:
        consumer.assign([kafka.TopicPartition(topic, 0, 0)])

        def reached_end(remaining: float) -> bool:
            nonlocal offset
            while remaining > 0:
                started = time.monotonic()
                record = consumer.poll(min(1, remaining))
                remaining -= time.monotonic() - started
                if record is None:
                    break
                error = record.error()
                if error is not None:
                    if error.code() != kafka.KafkaError._PARTITION_EOF:
                        raise StackError(f"Kafka replay verification failed: {error}")
                    if offset != len(REPLAY) or record.offset() != offset:
                        raise StackError(
                            f"Kafka replay ended at offset {record.offset()} after "
                            f"{offset} records; expected {len(REPLAY)} records."
                        )
                    return True
                if offset >= len(REPLAY):
                    raise StackError(
                        f"Unexpected Kafka replay record at offset {offset}."
                    )
                expected = json.dumps(REPLAY[offset], sort_keys=True)
                try:
                    actual = json.dumps(json.loads(record.value()), sort_keys=True)
                except (TypeError, ValueError) as error:
                    raise StackError(
                        f"Invalid Kafka JSON at offset {offset}: {error}"
                    ) from error
                if (
                    record.topic(),
                    record.partition(),
                    record.offset(),
                    record.key(),
                    actual,
                ) != (topic, 0, offset, key, expected):
                    raise StackError(
                        f"Incorrect Kafka replay record at offset {offset}: "
                        f"partition={record.partition()} offset={record.offset()} "
                        f"key={record.key()!r} payload={actual}; expected key={key!r} payload={expected}"
                    )
                offset += 1
            return False

        wait_for(reached_end, "the complete Kafka replay and partition end", timeout)
    finally:
        consumer.close()
    print(f"Kafka: verified {offset} exact replay records, including keys.", flush=True)


def publish_fixture(
    stack: Stack, broker: str, topic: str
) -> tuple[list[list[object]], list[str]]:
    replay(stack, broker, topic)
    check_kafka_replay(broker, topic, stack.timeout)
    diagnoses = send_probes(broker, topic)
    precise_offset = len(REPLAY) + len(diagnoses)
    first_rows = [
        expected_row(topic, offset, event) for offset, event in enumerate(REPLAY)
    ]
    first_rows.append(expected_row(topic, precise_offset, PRECISE))
    return first_rows, diagnoses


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
