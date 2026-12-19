"""Quickstart checks without a running Docker engine."""

import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import energy_demo as demo
from scripts.stack import ROOT, StackError


@pytest.mark.parametrize("change", ["missing", "incomplete", "wrong"])
def test_verify_rejects_bad_minutes(change: str) -> None:
    stack = Mock()
    rows = list(demo.EXPECTED)
    if change == "missing":
        rows.pop()
    elif change == "incomplete":
        rows[2] = rows[2].replace("|10|0|20", "|10||20")
    else:
        rows[2] = rows[2].replace("|20|", "|21|")
    stack.sql.return_value = "\n".join(rows)
    with pytest.raises(StackError, match="Unexpected minute"):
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
    stack.sql.side_effect = ["", "18", "\n".join(demo.EXPECTED)]
    mock_session = Mock()
    cleanup = Mock()
    prepare = Mock(return_value=(Path("python"), Path("data")))
    replay = Mock()
    monkeypatch.setattr(signal, "signal", Mock())
    monkeypatch.setattr(demo, "prepare", prepare)
    monkeypatch.setattr(demo, "replay", replay)
    monkeypatch.setattr(demo, "isolated_stack", lambda: stack)
    monkeypatch.setattr(demo, "submit", Mock(return_value="job"))
    monkeypatch.setattr(demo, "watermark", Mock(return_value=1767225780000))
    monkeypatch.setattr(demo, "diagnostics", Mock())
    monkeypatch.setattr(demo, "session", mock_session)
    monkeypatch.setattr(demo, "cleanup", cleanup)
    assert demo.main([]) == status
    assert prepare.call_args.kwargs == {"seed": 42, "changes": 10}
    cleanup.assert_called_once_with(stack)
    if error is None:
        replay.assert_called_once_with(
            stack, Path("python"), Path("data"), 120, demo.END
        )
        mock_session.assert_called_once_with(stack)
    else:
        mock_session.assert_not_called()
