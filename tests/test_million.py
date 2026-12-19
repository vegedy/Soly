"""Fast checks for the opt-in load runner. No Kafka or Docker required."""

import signal
import subprocess
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import check_million as load
from scripts.simulator_replay import replay
from scripts.stack import StackError

COUNTS = "1000000|8|1200011|2200019"
PROGRESS = "2200019|200001|6"
END_MS = 1_779_225_660_000


def test_replay_uses_the_simulator_interval_and_drains_without_pacing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    stack = Mock(topic="fresh", env={"SOLY_KAFKA_PORT": "9001"})
    replay(stack, Path("python"), Path("test.jsonl"), 900, load.END)
    command = run.call_args.args[0]
    assert command[:3] == ["python", "-m", "soly_ingestion.replay"]
    options = dict(zip(command[3::2], command[4::2], strict=True))
    assert options["--topic"] == "fresh"
    assert options["--broker"] == "localhost:9001"
    assert options["--speed"] == "0"
    assert options["--drain-ticks"] == "5"
    assert options["--start"] == "2026-01-01T00:00:00+00:00"
    assert options["--end"] == "2026-05-19T21:21:00+00:00"
    assert run.call_args.kwargs["timeout"] == 900
    assert run.call_args.kwargs["check"]


@pytest.mark.parametrize(
    ("progress", "watermark"),
    [
        (PROGRESS, None),
        (PROGRESS, END_MS - 1),
        ("2200018|200001|6", END_MS),
        ("2200019|200001|5", END_MS),
    ],
)
def test_incomplete_sink_or_watermark_times_out_with_progress(
    monkeypatch: pytest.MonkeyPatch, progress: str, watermark: int | None
) -> None:
    stack = Mock(topic="fresh")
    stack.sql.return_value = progress
    monkeypatch.setattr(load, "time", Mock(monotonic=Mock(side_effect=[0, 1, 1])))
    monkeypatch.setattr(load, "checked_job", Mock())
    monkeypatch.setattr(load, "watermark", Mock(return_value=watermark))
    with pytest.raises(StackError, match="Timed out.*transport.*energy watermark"):
        load.await_results(stack, "transport", "energy", "evaluation", 1)


def test_progress_is_scoped_and_exact_watermark_is_sufficient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stack = Mock(topic="fresh")
    stack.sql.return_value = PROGRESS
    monkeypatch.setattr(load, "checked_job", Mock())
    watermark = Mock(return_value=END_MS)
    monkeypatch.setattr(load, "watermark", watermark)
    assert (
        load.await_results(stack, "raw", "energy", "run-id", time.monotonic() + 10)
        == END_MS
    )
    assert watermark.call_args.args[1] == "energy"
    sql = stack.sql.call_args.args[0]
    assert "source_topic = 'fresh'" in sql and "evaluation_id = 'run-id'" in sql


def test_verify_requires_both_scoped_postgres_proofs() -> None:
    stack = Mock(topic="fresh")
    stack.sql.side_effect = [COUNTS, "1200006|0|"]
    report = load.verify(stack, "my-evaluation", 42, time.monotonic() + 10)
    raw, energy = [call.args[0] for call in stack.sql.call_args_list]
    assert "source_topic = 'fresh'" in raw
    assert "evaluation_id = 'my-evaluation'" in energy
    assert "0\t20\n1\t10\n2\t10\n" in energy and "100000\t" in energy
    assert "changes=1000000 snapshots=8 ticks=1200011" in report
    assert "minutes=200001 metrics=6 rows=1200006" in report


@pytest.mark.parametrize(
    ("counts", "energy", "error"),
    [
        ("999999|9|1200011|2200019", "1200006|0|", "999999"),
        ("1000000|8|1200010|2200018", "1200006|0|", "2200018"),
        (COUNTS, "1200005|0|", "1200005"),
        (COUNTS, "1200006|1|minute=4 metric=house", "minute=4 metric=house"),
    ],
)
def test_incorrect_postgres_results_fail(counts: str, energy: str, error: str) -> None:
    stack = Mock(topic="fresh")
    stack.sql.side_effect = [counts, energy]
    with pytest.raises(StackError, match=error):
        load.verify(stack, "test", 42, time.monotonic() + 10)


def test_report_measures_only_replay_through_database_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stack = Mock(topic="fresh", docker="docker")
    stack.call.side_effect = [
        Mock(stdout=value) for value in ("abc123", "", "linux/amd64")
    ]
    monkeypatch.setattr(load, "time", Mock(monotonic=Mock(side_effect=[100, 500])))
    monkeypatch.setattr(load, "submit_job", Mock(return_value="transport"))
    monkeypatch.setattr(load, "wait_running", Mock())
    submit = Mock(return_value="energy")
    monkeypatch.setattr(load, "submit_energy", submit)
    publish = Mock()
    monkeypatch.setattr(load, "replay", publish)
    progress = Mock(return_value=END_MS)
    monkeypatch.setattr(load, "await_results", progress)
    verify = Mock(return_value="verified")
    monkeypatch.setattr(load, "verify", verify)
    cleanup = Mock()
    monkeypatch.setattr(load, "cleanup", cleanup)
    report = load.run(stack, Path("python"), Path("data"), 7, 600)
    evaluation = submit.call_args.kwargs["evaluation"]
    publish.assert_called_once_with(stack, Path("python"), Path("data"), 600, load.END)
    progress.assert_called_once_with(stack, "transport", "energy", evaluation, 700)
    verify.assert_called_once_with(stack, evaluation, 7, 700)
    cleanup.assert_called_once_with(stack)
    assert f"commit=abc123 seed=7 topic=fresh evaluation_id={evaluation}" in report
    assert "Docker=linux/amd64" in report
    assert "400.000s, 2500.00 changes/s" in report


def test_failure_diagnoses_and_removes_only_the_disposable_project(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stack = Mock(topic="fresh")
    stack.up.side_effect = StackError("start failed")
    diagnostics = Mock()
    cleanup = Mock()
    monkeypatch.setattr(
        load, "prepare", Mock(return_value=(Path("python"), Path("data")))
    )
    monkeypatch.setattr(load, "isolated_stack", Mock(return_value=stack))
    monkeypatch.setattr(load, "diagnostics", diagnostics)
    monkeypatch.setattr(load, "cleanup", cleanup)
    monkeypatch.setattr(signal, "signal", Mock())
    assert load.main([]) == 1
    diagnostics.assert_called_once_with(stack, None)
    cleanup.assert_called_once_with(stack)
    output = capsys.readouterr()
    assert "start failed" in output.err
    assert "passed" not in output.out
