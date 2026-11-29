import os
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.audit_historical_artifact_job_logs import ORIGINAL, RECOVERED
from scripts.discover_historical_archive_candidates import discover, _published_extracted_targets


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
    assert partial["budget_frontier"] == {
        "partially_enumerated_directory": ".",
        "queued_unentered_directories": [],
    }
    complete = discover(tmp_path, 2)
    assert complete["complete_within_scope"]
    assert complete["budget_frontier"] == {
        "partially_enumerated_directory": None,
        "queued_unentered_directories": [],
    }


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


def test_extracted_targets_are_exact_published_run_suffixes():
    targets = _published_extracted_targets()
    assert len(targets) == 80
    assert list(targets.values()).count("trace") == 40
    assert list(targets.values()).count("report") == 40
    run_id = "aa185c03-6495-422b-ba5d-a891947a4fd8"
    assert targets[("D3", run_id + ".json")] == "trace"
    assert targets[(run_id, "research_report.md")] == "report"


def test_extracted_discovery_keeps_all_copies_and_exact_suffixes(tmp_path):
    targets = {("D3", "run-a.json"): "trace",
               ("run-a", "research_report.md"): "report"}
    for name in ("copy1/D3/run-a.json", "copy2/D3/run-a.json",
                 "copy1/run-a/research_report.md", "copy1/D6/run-a.json",
                 "copy1/run-a/RESEARCH_REPORT.MD", "copy1/unrelated/research_report.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    with patch.object(Path, "open", side_effect=AssertionError("content read")), \
            patch("builtins.open", side_effect=AssertionError("content read")):
        result = discover(tmp_path, extracted_targets=targets)
    assert result["complete_within_scope"]
    assert result["schema_version"] == 7
    assert result["extracted_expected_suffix_count"] == 2
    assert result["extracted_candidates"] == [
        {"path": "copy1/D3/run-a.json", "size_bytes": 0, "kind": "trace"},
        {"path": "copy1/run-a/research_report.md", "size_bytes": 0, "kind": "report"},
        {"path": "copy2/D3/run-a.json", "size_bytes": 0, "kind": "trace"},
    ]
    assert result["relocated_trace_candidates"] == [
        {"path": "copy1/D6/run-a.json", "size_bytes": 0,
         "expected_suffix": "D3/run-a.json"},
    ]
    assert result["extracted_observed_suffix_count"] == 2
    assert result["extracted_target_coverage"] == [
        {"suffix": "D3/run-a.json", "kind": "trace", "observed_copy_count": 2},
        {"suffix": "run-a/research_report.md", "kind": "report", "observed_copy_count": 1},
    ]
    default = discover(tmp_path)
    assert default["schema_version"] == 3
    assert "extracted_candidates" not in default
    assert "extracted_target_coverage" not in default
    assert "extracted_observed_suffix_count" not in default
    assert "relocated_trace_candidates" not in default
    assert "extracted_layout_coverage" not in default


def test_duplicate_copies_cannot_hide_missing_historical_targets(tmp_path):
    targets = {("D3", "run-a.json"): "trace",
               ("run-a", "research_report.md"): "report",
               ("D6", "run-b.json"): "trace",
               ("run-b", "research_report.md"): "report"}
    for index in range(4):
        path = tmp_path / str(index) / "D3" / "run-a.json"
        path.parent.mkdir(parents=True)
        path.touch()
    result = discover(tmp_path, extracted_targets=targets)
    assert result["complete_within_scope"]
    assert len(result["extracted_candidates"]) == result["extracted_expected_suffix_count"] == 4
    assert result["extracted_observed_suffix_count"] == 1
    assert result["extracted_target_coverage"] == [
        {"suffix": "D3/run-a.json", "kind": "trace", "observed_copy_count": 4},
        {"suffix": "D6/run-b.json", "kind": "trace", "observed_copy_count": 0},
        {"suffix": "run-a/research_report.md", "kind": "report", "observed_copy_count": 0},
        {"suffix": "run-b/research_report.md", "kind": "report", "observed_copy_count": 0},
    ]


def test_empty_scope_retains_all_expected_targets(tmp_path):
    targets = _published_extracted_targets()
    result = discover(tmp_path, extracted_targets=targets)
    assert result["complete_within_scope"]
    assert result["extracted_observed_suffix_count"] == 0
    assert len(result["extracted_target_coverage"]) == 80
    assert all(row["observed_copy_count"] == 0
               for row in result["extracted_target_coverage"])


def test_extracted_discovery_uses_same_entry_budget(tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    result = discover(tmp_path, 1, extracted_targets={("D3", "run-a.json"): "trace"})
    assert not result["complete_within_scope"]
    assert result["entry_budget_exhausted"]
    assert result["extracted_candidates"] == []
    assert result["extracted_observed_suffix_count"] == 0
    assert result["extracted_target_coverage"] == [
        {"suffix": "D3/run-a.json", "kind": "trace", "observed_copy_count": 0},
    ]


def test_extracted_target_anchor_failure_prevents_search(monkeypatch, tmp_path, capsys):
    from scripts import discover_historical_archive_candidates as discovery
    from scripts import verify_published_main_study_inputs as published
    monkeypatch.setattr("sys.argv", ["discover", "--root", str(tmp_path),
                                    "--include-extracted"])
    with patch.object(published, "verify_published_frozen_inputs",
                      side_effect=ValueError("synthetic anchor mismatch")), \
            patch.object(discovery, "discover", side_effect=AssertionError("scan started")):
        with pytest.raises(SystemExit) as exc:
            discovery.main()
    assert exc.value.code == 2
    assert capsys.readouterr().out == ""


def test_flattened_trace_candidates_do_not_inflate_exact_coverage(tmp_path):
    targets = {("D3", "run-a.json"): "trace",
               ("run-a", "research_report.md"): "report",
               ("P6", "run-b.json"): "trace"}
    for name in ("run-a.json", "flat/run-a.json", "flat/run-b.json",
                 "flat/RUN-A.JSON", "flat/run-a.json.bak",
                 "flat/unrelated.json", "flat/research_report.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    with patch.object(Path, "open", side_effect=AssertionError("content read")), \
            patch("builtins.open", side_effect=AssertionError("content read")):
        result = discover(tmp_path, extracted_targets=targets)
    assert result["complete_within_scope"]
    assert result["extracted_candidates"] == []
    assert result["extracted_observed_suffix_count"] == 0
    assert all(row["observed_copy_count"] == 0
               for row in result["extracted_target_coverage"])
    assert result["relocated_trace_candidates"] == [
        {"path": "flat/run-a.json", "size_bytes": 0,
         "expected_suffix": "D3/run-a.json"},
        {"path": "flat/run-b.json", "size_bytes": 0,
         "expected_suffix": "P6/run-b.json"},
        {"path": "run-a.json", "size_bytes": 0,
         "expected_suffix": "D3/run-a.json"},
    ]


def test_exact_trace_is_not_also_a_relocated_candidate(tmp_path):
    path = tmp_path / "D3" / "run-a.json"
    path.parent.mkdir()
    path.touch()
    result = discover(tmp_path, extracted_targets={("D3", "run-a.json"): "trace"})
    assert result["extracted_observed_suffix_count"] == 1
    assert result["relocated_trace_candidates"] == []


def test_layout_coverage_does_not_combine_separate_backup_roots(tmp_path):
    targets = {("D3", "run-a.json"): "trace",
               ("run-a", "research_report.md"): "report",
               ("D6", "run-b.json"): "trace",
               ("run-b", "research_report.md"): "report"}
    for name in ("backup1/experiment_traces/D3/run-a.json",
                 "backup1/run-a/research_report.md",
                 "backup1/experiment_traces/D6/run-b.json",
                 "backup2/run-b/research_report.md",
                 "flat/D6/run-b.json",
                 "relocated/run-b.json"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    result = discover(tmp_path, extracted_targets=targets)
    assert result["complete_within_scope"]
    assert result["extracted_observed_suffix_count"] == 4
    assert result["extracted_layout_coverage"] == [
        {"relative_output_root": "backup1",
         "observed_trace_count": 2, "observed_report_count": 1,
         "observed_pair_count": 1, "expected_pair_count": 2,
         "unpaired_trace_run_ids": ["run-b"], "unpaired_report_run_ids": [],
         "observed_pair_run_ids": ["run-a"]},
        {"relative_output_root": "backup2",
         "observed_trace_count": 0, "observed_report_count": 1,
         "observed_pair_count": 0, "expected_pair_count": 2,
         "unpaired_trace_run_ids": [], "unpaired_report_run_ids": ["run-b"],
         "observed_pair_run_ids": []},
    ]


def test_layout_coverage_includes_scan_root_and_preserves_duplicate_layouts(tmp_path):
    targets = {("D3", "run-a.json"): "trace",
               ("run-a", "research_report.md"): "report"}
    for prefix in (tmp_path, tmp_path / "nested" / "outputs"):
        for name in ("experiment_traces/D3/run-a.json", "run-a/research_report.md"):
            path = prefix / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
    with patch.object(Path, "open", side_effect=AssertionError("content read")), \
            patch("builtins.open", side_effect=AssertionError("content read")):
        result = discover(tmp_path, extracted_targets=targets)
    assert result["extracted_observed_suffix_count"] == 2
    assert result["extracted_layout_coverage"] == [
        {"relative_output_root": root,
         "observed_trace_count": 1, "observed_report_count": 1,
         "observed_pair_count": 1, "expected_pair_count": 1,
         "unpaired_trace_run_ids": [], "unpaired_report_run_ids": [],
         "observed_pair_run_ids": ["run-a"]}
        for root in (".", "nested/outputs")
    ]


def test_directory_added_after_root_enumeration_invalidates_complete_receipt(tmp_path):
    child = tmp_path / "child"
    child.mkdir()
    real_scandir = os.scandir

    def scan(path):
        if path == child:
            (tmp_path / "late-arriving-file").touch()
        return real_scandir(path)

    with patch("os.scandir", side_effect=scan):
        result = discover(tmp_path)
    assert result["scan_root"] == str(tmp_path)
    assert not result["complete_within_scope"]
    assert not result["entry_budget_exhausted"]
    assert {"path": ".", "errno": None, "reason": "directory_changed"} in result["errors"]


def test_replaced_pending_directory_is_not_scanned(tmp_path):
    from contextlib import contextmanager

    child = tmp_path / "child"
    child.mkdir()
    real_scandir = os.scandir
    entered = []

    @contextmanager
    def scan(path):
        entered.append(path)
        with real_scandir(path) as entries:
            yield entries
        if path == tmp_path:
            child.rename(tmp_path / "old-child")
            child.mkdir()
            (child / (ORIGINAL["artifact_name"] + ".zip")).touch()

    with patch("os.scandir", side_effect=scan):
        result = discover(tmp_path)
    assert not result["complete_within_scope"]
    assert child not in entered
    assert result["candidates"] == []
    assert {"path": "child", "errno": None, "reason": "directory_changed"} in result["errors"]


def test_scope_is_recorded_even_for_an_empty_search(tmp_path):
    roots = [tmp_path / "first", tmp_path / "second"]
    for root in roots:
        root.mkdir()
    receipts = [discover(root) for root in roots]
    assert all(receipt["complete_within_scope"] for receipt in receipts)
    assert [receipt["scan_root"] for receipt in receipts] == [str(root) for root in roots]


def test_budget_frontier_identifies_partial_and_queued_subtrees(tmp_path):
    for name in ("first", "second"):
        subtree = tmp_path / name
        subtree.mkdir()
        (subtree / (ORIGINAL["artifact_name"] + ".zip")).touch()
    partial = discover(tmp_path, 2)
    assert partial["entry_budget_exhausted"]
    assert not partial["complete_within_scope"]
    assert partial["candidates"] == []
    frontier = partial["budget_frontier"]
    current = frontier["partially_enumerated_directory"]
    queued = frontier["queued_unentered_directories"]
    # scandir ordering varies by filesystem; both subtrees remain unsearched.
    assert len(queued) == 1
    assert {current, *queued} == {"first", "second"}
    for subtree in (current, *queued):
        followup = discover(tmp_path / subtree, 1)
        assert followup["complete_within_scope"]
        assert len(followup["candidates"]) == 1


def test_frontier_with_extracted_mode_and_exact_budget(tmp_path):
    root = tmp_path / "outputs"
    root.mkdir()
    (root / "run-a.json").touch()
    targets = {("D3", "run-a.json"): "trace"}
    partial = discover(tmp_path, 1, extracted_targets=targets)
    assert partial["budget_frontier"] == {
        "partially_enumerated_directory": "outputs",
        "queued_unentered_directories": [],
    }
    complete = discover(tmp_path, 2, extracted_targets=targets)
    assert complete["complete_within_scope"]
    assert complete["budget_frontier"] == {
        "partially_enumerated_directory": None,
        "queued_unentered_directories": [],
    }
    assert len(complete["relocated_trace_candidates"]) == 1
