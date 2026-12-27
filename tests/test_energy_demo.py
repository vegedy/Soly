"""Quickstart checks without a running Docker engine."""

import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import energy_demo as demo
from scripts.stack import ROOT, StackError

COVERAGE = (
    "demo_001|2026-08-21 10:00:00|battery_charge|40|40|f|60|0|0|0|[]",
    "demo_001|2026-08-21 10:00:00|battery_discharge|0|0|f|60|0|0|0|[]",
    "demo_001|2026-08-21 10:00:00|grid_export|10|10|f|60|0|0|0|[]",
    "demo_001|2026-08-21 10:00:00|grid_import|0|0|f|60|0|0|0|[]",
    "demo_001|2026-08-21 10:00:00|house|10|10|f|60|0|0|0|[]",
    "demo_001|2026-08-21 10:00:00|pv|60|60|f|60|0|0|0|[]",
    "demo_001|2026-08-21 20:00:00|battery_charge|0|0|f|60|0|0|0|[]",
    "demo_001|2026-08-21 20:00:00|battery_discharge|10|10|f|60|0|0|0|[]",
    "demo_001|2026-08-21 20:00:00|grid_export|0|0|f|60|0|0|0|[]",
    "demo_001|2026-08-21 20:00:00|grid_import|0|0|f|60|0|0|0|[]",
    "demo_001|2026-08-21 20:00:00|house|10|10|f|60|0|0|0|[]",
    "demo_001|2026-08-21 20:00:00|pv|0|0|f|60|0|0|0|[]",
)


@pytest.mark.parametrize("change", ["missing", "incomplete", "wrong"])
def test_verify_rejects_bad_minutes(change: str) -> None:
    stack = Mock()
    rows = list(demo.EXPECTED)
    if change == "missing":
        rows.pop()
    elif change == "incomplete":
        rows[1] = rows[1].replace("|0|0|0|0|", "||0|0|0|")
    else:
        rows[0] = rows[0].replace("|60|", "|61|")
    stack.sql.return_value = "\n".join(rows)
    with pytest.raises(StackError, match="Unexpected minute"):
        demo.verify(stack)


def test_verify_rejects_incomplete_coverage_for_zero() -> None:
    stack = Mock()
    coverage = (*COVERAGE[:-1], COVERAGE[-1].replace("|f|60|0|", "|f|59|1|"))
    stack.sql.side_effect = ["\n".join(demo.EXPECTED), "\n".join(coverage)]
    with pytest.raises(StackError, match="Unexpected minute coverage"):
        demo.verify(stack)


@pytest.mark.parametrize("tty", [True, False])
def test_psql_inherits_input_and_uses_demo_files(
    monkeypatch: pytest.MonkeyPatch, tty: bool
) -> None:
    stack = Mock(base=["docker", "compose", "-p", "isolated"])
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "stdin", Mock(isatty=lambda: tty))
    monkeypatch.setattr(sys, "stdout", Mock(isatty=lambda: tty))
    demo.session(stack)
    args = run.call_args.args[0]
    assert args[:5] == [*stack.base, "exec"]
    assert ("-T" in args) is not tty
    assert "evaluation_id=soly-demo" in args
    assert f"minute_starts={demo.MINUTE_STARTS}" in args
    assert "timeout" not in run.call_args.kwargs
    for name in ("minutes.sql", "coverage.sql"):
        stack.compose.assert_any_call(
            "cp", str(ROOT / "sql" / name), f"postgres:/tmp/{name}"
        )


@pytest.mark.parametrize(
    ("error", "status"), [(None, 0), (KeyboardInterrupt(), 130), (StackError("up"), 1)]
)
def test_demo_cleans_its_own_stack(
    monkeypatch: pytest.MonkeyPatch, error: BaseException | None, status: int
) -> None:
    stack = Mock(topic="isolated", timeout=5)
    stack.up.side_effect = error
    stack.sql.side_effect = ["", "12", "\n".join(demo.EXPECTED), "\n".join(COVERAGE)]
    mock_session = Mock()
    cleanup = Mock()
    prepare = Mock(return_value=(Path("python"), Path("data")))
    replay = Mock()
    monkeypatch.setattr(signal, "signal", Mock())
    monkeypatch.setattr(demo, "prepare_dataset", prepare)
    monkeypatch.setattr(demo, "replay", replay)
    monkeypatch.setattr(demo, "isolated_stack", lambda: stack)
    monkeypatch.setattr(demo, "submit", Mock(return_value="job"))
    monkeypatch.setattr(
        demo, "watermark", Mock(return_value=int(demo.END.timestamp() * 1000))
    )
    monkeypatch.setattr(demo, "diagnostics", Mock())
    monkeypatch.setattr(demo, "session", mock_session)
    monkeypatch.setattr(demo, "cleanup", cleanup)
    assert demo.main([]) == status
    assert prepare.call_args.args[1] == ["--scenario", "day-night"]
    cleanup.assert_called_once_with(stack)
    if error is None:
        replay.assert_called_once_with(
            stack, Path("python"), Path("data"), 120, demo.END, start=demo.START
        )
        mock_session.assert_called_once_with(stack)
    else:
        mock_session.assert_not_called()
