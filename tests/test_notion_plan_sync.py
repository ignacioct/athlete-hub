"""Run with: uv run python -m tests.test_notion_plan_sync"""

import json
import tempfile
from pathlib import Path
from unittest import mock

from src import notion_plan_sync
from src.notion_plan_sync import diff_plans, rows_to_plan


def _row(week_start, km, long_run=None):
    return {
        "properties": {
            "Week start": {"type": "date", "date": {"start": week_start, "end": None} if week_start else None},
            "Planned km": {"type": "number", "number": km},
            "Planned long run (km)": {"type": "number", "number": long_run},
        }
    }


def test_rows_to_plan_sorts_skips_unplanned_and_keeps_long_only_when_set():
    rows = [
        _row("2026-12-07", 28, 12),
        _row("2026-11-30", 27.0, 12),
        _row("2026-11-23", 22),
        _row("2026-08-31", None),  # history row without a plan
        _row(None, 40),
        _row("2027-02-08", 43, 21.1),
    ]
    assert rows_to_plan(rows) == {
        "2026-11-23": {"km": 22},
        "2026-11-30": {"km": 27, "long": 12},
        "2026-12-07": {"km": 28, "long": 12},
        "2027-02-08": {"km": 43, "long": 21.1},
    }


def test_rows_to_plan_rejects_non_monday():
    try:
        rows_to_plan([_row("2026-12-08", 30)])
    except RuntimeError as e:
        assert "2026-12-08" in str(e)
    else:
        raise AssertionError("expected a RuntimeError")


def test_diff_plans():
    old = {"2026-11-30": {"km": 40, "long": 14}, "2026-12-07": {"km": 35}, "2026-12-14": {"km": 45}}
    new = {"2026-11-30": {"km": 27, "long": 12}, "2026-12-07": {"km": 35}, "2026-12-21": {"km": 44}}
    assert diff_plans(old, new) == [
        "2026-11-30 {'km': 40, 'long': 14} -> {'km': 27, 'long': 12}",
        "2026-12-14 removed",
        "2026-12-21 added {'km': 44}",
    ]


def test_sync_writes_only_on_change_and_keeps_file_when_empty():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "plan.json"
        path.write_text(json.dumps({"_source": "x", "weeks": {"2026-11-30": {"km": 40}}}))
        with mock.patch.object(notion_plan_sync, "fetch_rows", return_value=[_row("2026-11-30", 27, 12)]):
            assert notion_plan_sync.sync(path)["changes"] == ["2026-11-30 {'km': 40} -> {'km': 27, 'long': 12}"]
            assert json.loads(path.read_text())["weeks"] == {"2026-11-30": {"km": 27, "long": 12}}
            mtime = path.stat().st_mtime_ns
            assert notion_plan_sync.sync(path)["changes"] == []
            assert path.stat().st_mtime_ns == mtime
        with mock.patch.object(notion_plan_sync, "fetch_rows", return_value=[]):
            try:
                notion_plan_sync.sync(path)
            except RuntimeError:
                pass
            else:
                raise AssertionError("expected a RuntimeError")
        assert json.loads(path.read_text())["weeks"] == {"2026-11-30": {"km": 27, "long": 12}}


if __name__ == "__main__":
    test_rows_to_plan_sorts_skips_unplanned_and_keeps_long_only_when_set()
    test_rows_to_plan_rejects_non_monday()
    test_diff_plans()
    test_sync_writes_only_on_change_and_keeps_file_when_empty()
    print("ok")
