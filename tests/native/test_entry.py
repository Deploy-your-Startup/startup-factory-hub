import sys

import pytest

from windmill_factory import entry


def test_failed_station_names_the_place_but_not_the_message(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["entry", "execute_stage", "{}"])
    monkeypatch.setattr(entry.core, "init", lambda: None)
    monkeypatch.setattr(entry, "EXECUTION", {"execute_stage": lambda **_: entry.execution.FAILURES["private-token"]})
    with pytest.raises(RuntimeError) as failure:
        entry.main()
    printed = capsys.readouterr().err
    assert "Failed at KeyError in entry.py:" in printed
    assert "private-token" not in printed + str(failure.value)
