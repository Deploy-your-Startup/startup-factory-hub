"""The job log names where a station failed without repeating the error text."""

import json

import pytest

from windmill_factory import core, entry, execution


def test_failed_station_logs_its_origin_only(tmp_path, monkeypatch, capsys):
    # GIVEN a station that fails with an unexpected error whose text holds a credential
    def broken(run_id, stage):
        raise KeyError("token-fixture")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(core, "init", lambda: None)
    monkeypatch.setattr(entry.signal, "signal", lambda *_: None)
    monkeypatch.setitem(entry.EXECUTION, "execute_stage", broken)
    monkeypatch.setattr(entry.sys, "argv", ["entry", "execute_stage", json.dumps({"run_id": "1", "stage": "result"})])
    # WHEN Windmill runs the station job
    with pytest.raises(RuntimeError) as failure:
        entry.main()
    # THEN the owner reads the general message and the log leads to the code, never to the text
    assert str(failure.value) == execution.FAILURES["station"][0]
    log = capsys.readouterr().err
    assert "Station failed: KeyError at entry.main:" in log and "entry.call:" in log
    assert "token-fixture" not in log
