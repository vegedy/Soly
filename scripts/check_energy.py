"""Check energy results and watermarks in the disposable pipeline stack."""

import json
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Any
from urllib.request import urlopen

from scripts.check_transport import (
    cancel_job,
    checked_job,
    flink_url,
    wait_for,
    wait_running,
    wire,
)
from scripts.stack import ROOT, Stack, StackError

BASE = datetime(2026, 10, 6, 11, tzinfo=UTC)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
BASE_US = (BASE - EPOCH) // timedelta(microseconds=1)
EVALUATION = "pipeline-energy"
FAST = "demo_001"
SLOW = "slow_installation"
PARTITIONS = 3


def at(seconds: int, us: int = 0) -> str:
    return (
        (BASE + timedelta(seconds=seconds, microseconds=us))
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def tick(installation: str, seconds: int) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "event_type": "tick",
        "installation_id": installation,
        "ts": at(seconds),
    }


def change(entity: str, state: str, seconds: int, us: int = 0) -> dict[str, Any]:
    return {"entity_id": f"sensor.demo_{entity}", "state": state, "ts": at(seconds, us)}


def measurement(**raw: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "event_type": "measurement",
        "installation_id": FAST,
        "measurement_kind": "change",
        **raw,
    }


def submit(
    stack: Stack,
    topic: str,
    run: int,
    track_job: Callable[[str], None],
    *,
    evaluation: str = EVALUATION,
    start: str = at(-10),
    end: str = at(130),
    profiles: tuple[str, ...] = ("/tmp/energy-fast.json", "/tmp/energy-slow.json"),
) -> str:
    output = stack.compose(
        "exec",
        "-T",
        "jobmanager",
        "/opt/flink/bin/flink",
        "run",
        "--detached",
        "--python",
        "/opt/soly/submit_energy_job.py",
        "--topic",
        topic,
        "--group-id",
        f"{topic}-energy-{run}",
        "--evaluation-id",
        evaluation,
        *(arg for path in profiles for arg in ("--profile", path)),
        "--start",
        start,
        "--end",
        end,
        "--idle-timeout-ms",
        "12000",
        timeout=90,
    ).stdout
    match = re.search(r"JobID ([0-9a-f]{32})", output)
    if not match:
        raise StackError("Flink did not report an energy job ID.")
    job = match[1]
    track_job(job)
    print(f"Energy run {run} submitted with JobID {job}", flush=True)

    wait_running(stack, job)
    return job


def watermark(stack: Stack, job: str, remaining: float) -> int | None:
    details = checked_job(stack, job, remaining)
    vertex = next(
        (
            item["id"]
            for item in details["vertices"]
            if "Energy UTC windows" in item["name"]
        ),
        None,
    )
    if vertex is None:
        raise StackError(f"Missing Energy UTC windows operator in Flink job {job}.")
    path = f"/jobs/{job}/vertices/{vertex}/subtasks/metrics?get=currentInputWatermark&agg=min"
    with urlopen(f"{flink_url(stack)}{path}", timeout=min(5, remaining)) as response:
        metrics = json.load(response)
    if not metrics or "min" not in metrics[0]:
        return None
    return int(Decimal(str(metrics[0]["min"])))


def partition_watermark(
    stack: Stack, job: str, partition: int, remaining: float
) -> int | None:
    details = checked_job(stack, job, remaining)
    vertex = next(
        item["id"]
        for item in details["vertices"]
        if "Energy partition watermarks" in item["name"]
    )
    path = (
        f"/jobs/{job}/vertices/{vertex}/subtasks/{partition}/metrics"
        "?get=Energy_partition_watermarks.currentOutputWatermark"
    )
    with urlopen(f"{flink_url(stack)}{path}", timeout=min(5, remaining)) as response:
        metrics = json.load(response)
    return int(metrics[0]["value"]) if metrics else None


def read_rows(stack: Stack) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = json.loads(
        stack.sql("""
        SELECT coalesce(json_agg(to_jsonb(w) || jsonb_build_object(
            'installation_id', convert_from(installation_id, 'UTF8')
        ) ORDER BY installation_id, window_start_us, metric)::text, '[]')
        FROM soly_energy_windows_v1 AS w;
    """),
        parse_float=Decimal,
    )
    return result


def require(condition: bool, message: str) -> None:
    if not condition:
        raise StackError(message)


def verify(rows: list[dict[str, Any]]) -> None:
    require(len(rows) == 48, f"Expected 48 energy rows, found {len(rows)}.")
    keyed = {
        (
            row["installation_id"],
            (row["window_start_us"] - BASE_US) // 1_000_000,
            row["metric"],
        ): row
        for row in rows
    }
    for (installation, second, _metric), row in keyed.items():
        start, end = max(-10, second), min(130, second + 60)
        require(
            second in {-60, 0, 60, 120}
            and row["evaluation_id"] == EVALUATION
            and row["result_version"] == 1
            and row["window_end_us"] == BASE_US + (second + 60) * 1_000_000
            and row["evaluation_start_us"] == BASE_US - 10_000_000
            and row["evaluation_end_us"] == BASE_US + 130_000_000
            and row["evaluated_start_us"] == BASE_US + start * 1_000_000
            and row["evaluated_end_us"] == BASE_US + end * 1_000_000
            and row["partial_window"] == (second in {-60, 120}),
            f"Wrong energy bounds: {row}",
        )
        if installation == SLOW:
            require(
                row["missing_us"] == (end - start) * 1_000_000
                and row["covered_energy_wh"] is None
                and row["energy_wh"] is None,
                f"Ticks produced coverage for the slow installation: {row}",
            )
    for metric, wh in (
        ("house", 10),
        ("pv", 15),
        ("grid_import", 5),
        ("grid_export", 0),
        ("battery_charge", 10),
        ("battery_discharge", 0),
    ):
        row = keyed[FAST, 0, metric]
        require(
            row["valid_us"] == 60_000_000
            and row["energy_wh"] is not None
            and abs(row["energy_wh"] - wh) <= Decimal("1e-12"),
            f"Wrong hand-calculated energy: {row}",
        )
    lead, middle, tail = (keyed[FAST, second, "house"] for second in (-60, 60, 120))
    require(
        lead["missing_us"] == 10_000_000 and lead["covered_energy_wh"] is None,
        f"Leading window backfilled: {lead}",
    )
    require(
        middle["valid_us"] == 40_000_001
        and middle["conflict_us"] == 9_999_999
        and middle["invalid_us"] == 10_000_000
        and middle["energy_wh"] is None
        and abs(middle["covered_energy_wh"] - Decimal("6.666666833333"))
        <= Decimal("1e-12")
        and json.loads(middle["quality_reasons"])
        == [
            {"reason": "conflict", "role": "battery_net"},
            {"reason": "invalid_numeric", "role": "pv"},
        ],
        f"Wrong missing/invalid/conflict or energy result: {middle}",
    )
    require(
        tail["valid_us"] == 10_000_000
        and tail["energy_wh"] is None
        and abs(tail["covered_energy_wh"] - Decimal("1.666666666667"))
        <= Decimal("1e-12"),
        f"Trailing window exceeded replay bounds: {tail}",
    )


def configure(stack: Stack, fixtures: Path) -> Path:
    sample = ROOT / "contracts/v1/examples/sensor-profile.json"
    profile = json.loads(sample.read_text(encoding="utf-8"))
    for name, installation in (("fast", FAST), ("slow", SLOW)):
        path = fixtures / f"energy-{name}.json"
        path.write_text(
            json.dumps({**profile, "installation_id": installation}), encoding="utf-8"
        )
        stack.compose("cp", str(path), f"jobmanager:/tmp/{path.name}")
    stack.sql((ROOT / "docker/energy-windows-v1.sql").read_text(encoding="utf-8"))
    return sample


def run_replay(
    stack: Stack, broker: str, topic: str, fixtures: Path, profile: Path
) -> None:
    data = fixtures / "events.jsonl"
    data.write_text(
        "\n".join(
            json.dumps(item)
            for item in [
                change("pv", "0.9", -100, 1),
                change("grid", "0.3", -100, 2),
                change("battery_net", "600", 0),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    metadata = fixtures / "metadata.json"
    metadata.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "snapshot_lines": [1, 2],
                "snapshot_valid_from": at(-10),
                "remaining_measurement_kind": "change",
            }
        ),
        encoding="utf-8",
    )
    stack.call(
        [
            sys.executable,
            "-m",
            "soly_ingestion.replay",
            "--input",
            str(data),
            "--metadata",
            str(metadata),
            "--profile",
            str(profile),
            "--installation-id",
            FAST,
            "--broker",
            broker,
            "--topic",
            topic,
            "--start",
            at(-10),
            "--end",
            at(60),
            "--speed",
            "0",
            "--drain-ticks",
            "1",
        ],
        timeout=60,
    )


def replay_partition(broker: str, topic: str, timeout: int) -> int:
    kafka = import_module("confluent_kafka")
    consumer = kafka.Consumer(
        {"bootstrap.servers": broker, "group.id": f"{topic}-probe"}
    )
    transient_codes = {
        kafka.KafkaError._ALL_BROKERS_DOWN,
        kafka.KafkaError._DESTROY_BROKER,
        kafka.KafkaError._TIMED_OUT,
        kafka.KafkaError._TRANSPORT,
    }
    high_offsets: list[int] = []
    last_error: Exception | None = None

    def offsets_known(remaining: float) -> bool:
        nonlocal last_error
        deadline = monotonic() + remaining
        for partition in range(len(high_offsets), PARTITIONS):
            remaining = deadline - monotonic()
            if remaining <= 0:
                return False
            last_error = None
            try:
                _, high = consumer.get_watermark_offsets(
                    kafka.TopicPartition(topic, partition), timeout=min(5, remaining)
                )
            except kafka.KafkaException as error:
                failure = error.args[0]
                if failure.fatal() or not (
                    failure.retriable() or failure.code() in transient_codes
                ):
                    raise StackError(
                        f"Cannot read Kafka offsets for {topic}[{partition}]: {failure}"
                    ) from error
                last_error = error
                return False
            high_offsets.append(high)
        return True

    try:
        wait_for(offsets_known, f"Kafka offsets for {topic}", timeout)
    except StackError as error:
        if last_error is None:
            raise
        raise StackError(
            f"{error} Last error for {topic}[{len(high_offsets)}]: {last_error}"
        ) from last_error
    finally:
        consumer.close()

    populated = [partition for partition, high in enumerate(high_offsets) if high]
    require(len(populated) == 1, f"Replay must occupy one partition: {populated}")
    return populated[0]


def check_energy(stack: Stack, broker: str, track_job: Callable[[str], None]) -> None:
    topic = f"{stack.topic}-energy"
    stack.kafka(
        "kafka-topics",
        "--create",
        "--topic",
        topic,
        "--partitions",
        str(PARTITIONS),
        "--replication-factor",
        "1",
    )
    kafka = import_module("confluent_kafka")
    producer = kafka.Producer({"bootstrap.servers": broker, "enable.idempotence": True})

    def send(partition: int, *events: dict[str, Any]) -> None:
        errors = []
        for event in events:
            producer.produce(
                topic,
                key=event["installation_id"].encode(),
                value=wire(event),
                partition=partition,
                on_delivery=lambda error, _: errors.append(error) if error else None,
            )
        if producer.flush(10) or errors:
            raise StackError("Kafka energy probe delivery failed.")

    with TemporaryDirectory(prefix="soly-energy-") as directory:
        fixtures = Path(directory)
        profile = configure(stack, fixtures)
        job = submit(stack, topic, 1, track_job)
        run_replay(stack, broker, topic, fixtures, profile)

    fast = replay_partition(broker, topic, stack.timeout)
    slow = (fast + 1) % PARTITIONS
    send(slow, tick(SLOW, 60))

    def observe(expected_seconds: int, keep_slow_at: int | None = None) -> None:
        expected = BASE_US // 1000 + expected_seconds * 1000 - 30_001

        def reached(remaining: float) -> bool:
            if keep_slow_at is not None:
                send(slow, tick(SLOW, keep_slow_at))
            current = watermark(stack, job, remaining)
            if current is None or current < expected:
                return False
            require(
                current == expected, f"Input watermark {current}, expected {expected}."
            )
            return True

        wait_for(reached, f"energy input watermark {expected}", stack.timeout)

    def no_target_window() -> None:
        require(
            all(row["window_start_us"] < BASE_US for row in read_rows(stack)),
            "First full minute was finalized too early.",
        )

    observe(60, 60)
    no_target_window()
    # Send the recovery before the conflict, plus a duplicate and simultaneous PV change.
    send(
        fast,
        measurement(**change("battery_net", "600", 90)),
        measurement(**change("battery_net", "0", 80, 1)),
        measurement(**change("pv", "0.9", 80, 1)),
        measurement(**change("battery_net", "0", 80, 1)),
        measurement(**change("battery_net", "0.0", 80, 1)),
        tick(FAST, 90),
    )
    send(slow, tick(SLOW, 90))
    observe(90, 90)
    no_target_window()
    send(fast, tick(FAST, 100))

    def fast_ready(remaining: float) -> bool:
        send(slow, tick(SLOW, 90))
        return (
            partition_watermark(stack, job, fast, remaining) == BASE_US // 1000 + 69_999
        )

    wait_for(
        fast_ready, "fast Kafka partition to cross the first minute", stack.timeout
    )
    observe(90, 90)
    no_target_window()
    send(slow, tick(SLOW, 100))
    observe(100, 100)

    def first_visible(remaining: float) -> bool:
        checked_job(stack, job, remaining)
        return any(row["window_start_us"] == BASE_US for row in read_rows(stack))

    wait_for(first_visible, "first complete energy minute in PostgreSQL", stack.timeout)
    send(
        fast,
        measurement(**change("pv", "unknown", 100)),
        measurement(
            **{
                **change("pv", "0.9", 42),
                "measurement_kind": "snapshot",
                "valid_from": at(110),
            }
        ),
        measurement(**change("pv", "99", 130)),
    )
    # Five ten-second grid ticks starting at the replay end, then inspect actual progress.
    send(fast, *(tick(FAST, second) for second in range(130, 171, 10)))
    # The fast partition may have gone idle while waiting for JDBC. Do not let
    # the slow partition close its windows before the final measurements arrive.
    wait_for(
        lambda remaining: (
            partition_watermark(stack, job, fast, remaining)
            == BASE_US // 1000 + 139_999
        ),
        "fast partition to process the final measurements and drain ticks",
        stack.timeout,
    )
    send(slow, *(tick(SLOW, second) for second in range(130, 171, 10)))
    observe(170)

    def complete(remaining: float) -> bool:
        checked_job(stack, job, remaining)
        return len(read_rows(stack)) >= 48

    wait_for(complete, "all energy rows in PostgreSQL", stack.timeout)
    expected = read_rows(stack)
    verify(expected)
    cancel_job(stack, job)

    # A sentinel value forces the second run to demonstrate a replacement, not just row counts.
    stack.sql("""
        UPDATE soly_energy_windows_v1 SET covered_energy_wh = 0, energy_wh = 0
        WHERE evaluation_id = 'pipeline-energy' AND installation_id = 'demo_001'::bytea
        AND energy_wh = 10 AND metric = 'house';
    """)
    require(read_rows(stack) != expected, "The UPSERT sentinel did not change a row.")
    job = submit(stack, topic, 2, track_job)
    observe(170)
    wait_for(
        lambda remaining: (
            bool(checked_job(stack, job, remaining)) and read_rows(stack) == expected
        ),
        "identical energy rows after JDBC UPSERT",
        stack.timeout,
    )

    send(fast, measurement(**change("pv", "50", 10)))

    def diagnosed(remaining: float) -> bool:
        checked_job(stack, job, remaining)
        logs = stack.compose(
            "logs", "--no-color", "taskmanager", timeout=min(10, remaining)
        ).stdout
        return f"SOLY_ENERGY_LATE topic={topic} partition={fast}" in logs

    wait_for(diagnosed, "late measurement diagnostic", stack.timeout)
    require(read_rows(stack) == expected, "A late record changed finalized results.")
    cancel_job(stack, job)
    print(
        "Energy: verified 10 Wh, active/idle watermarks, quality, partial windows, late data and UPSERT.",
        flush=True,
    )
