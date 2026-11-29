import os
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.audit_historical_artifact_job_logs import ORIGINAL, RECOVERED
from scripts.discover_historical_archive_candidates import discover


def test_size_and_name_discovery_without_reading_contents(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    renamed = nested / "renamed\narchive"
    with renamed.open("wb") as stream:
        stream.truncate(ORIGINAL["size_bytes"])
    named = tmp_path / (RECOVERED["artifact_name"].upper() + ".zip")
    named.touch()
    (tmp_path / "unrelated.zip").touch()
    with patch.object(Path, "open", side_effect=AssertionError("content read")), \
            patch("builtins.open", side_effect=AssertionError("content read")):
        result = discover(tmp_path)
    assert result["complete_within_scope"]
    assert result["entries_observed"] == 4
    assert result["candidates"] == sorted([
        {"path": renamed.relative_to(tmp_path).as_posix(), "size_bytes": ORIGINAL["size_bytes"],
         "matches": [{"role": ORIGINAL["role"], "reasons": ["recorded_size"]}]},
        {"path": named.name, "size_bytes": 0,
         "matches": [{"role": RECOVERED["role"], "reasons": ["recorded_name"]}]},
    ], key=lambda row: row["path"])


def test_budget_stop_is_not_an_empty_complete_search(tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).touch()
    partial = discover(tmp_path, 1)
    assert not partial["complete_within_scope"]
    assert partial["entry_budget_exhausted"]
    assert partial["entries_observed"] == 1
    assert discover(tmp_path, 2)["complete_within_scope"]


def test_directory_read_error_is_incomplete(tmp_path):
    child = tmp_path / "unreadable"
    child.mkdir()
    real_scandir = os.scandir
    def scan(path):
        if path == child:
            raise PermissionError(13, "synthetic denial")
        return real_scandir(path)
    with patch("os.scandir", side_effect=scan):
        result = discover(tmp_path)
    assert not result["complete_within_scope"]
    assert result["errors"] == [{"path": "unreadable", "errno": 13}]


def test_symlink_and_special_file_are_not_candidates(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "backup"
    root.mkdir()
    (outside / (ORIGINAL["artifact_name"] + ".zip")).touch()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    os.mkfifo(root / (RECOVERED["artifact_name"] + ".zip"))
    result = discover(root)
    assert result["complete_within_scope"]
    assert result["candidates"] == []
    assert result["excluded"] == {"link_or_reparse": 1, "other_device": 0, "special_file": 1}
    with pytest.raises(ValueError, match="real directories"):
        discover(root / "linked")


@pytest.mark.parametrize("limit", [0, -1, True, 100001])
def test_invalid_budget(tmp_path, limit):
    with pytest.raises(ValueError, match="entry budget"):
        discover(tmp_path, limit)
