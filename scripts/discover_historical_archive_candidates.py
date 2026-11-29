"""Bounded metadata-only search of an authorized, quiescent backup tree."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat

from scripts.audit_historical_artifact_job_logs import ORIGINAL, RECOVERED

MAX_ENTRIES = 100_000
DEFAULT_ENTRIES = 25_000


def _linked(info: os.stat_result) -> bool:
    # Windows junctions and other reparse points are not ordinary directories.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory_generation(info: os.stat_result) -> tuple:
    # Reading a directory can update atime; that is not a content change.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns,
            info.st_ctime_ns, getattr(info, "st_file_attributes", 0))


def _published_extracted_targets() -> dict[tuple[str, str], str]:
    """Derive exact two-component suffixes from the pinned historical run IDs."""
    from scripts import audit_human_eval_archive_readiness as readiness
    from scripts import verify_human_eval_automated_run_lineage as lineage
    from scripts import verify_published_main_study_inputs as published

    repo_root = published.ROOT
    published.verify_published_frozen_inputs(repo_root=repo_root)
    raw = readiness._capture_published_csv(
        repo_root, lineage.SUPPORT_REL, label="extracted recovery target CSV"
    )
    rows = lineage._read_study_csv(raw, path=repo_root / lineage.SUPPORT_REL)
    matrix = lineage._matrix(
        rows, label="published extracted recovery targets",
        expected_cells={(v, t) for v in lineage.VARIANTS for t in lineage.TASKS},
        run_identity=True,
    )
    targets = {}
    for (variant, _task), row in matrix.items():
        run_id = row["run_id"]
        targets[(variant, f"{run_id}.json")] = "trace"
        targets[(run_id, "research_report.md")] = "report"
    return targets


def _layout_coverage(extracted: list[dict], expected: dict[tuple[str, str], str]) -> list[dict]:
    """Group exact historical relative layouts without merging backup roots."""
    expected_traces = {suffix[1][:-5] for suffix, kind in expected.items()
                       if kind == "trace"}
    expected_reports = {suffix[0] for suffix, kind in expected.items()
                        if kind == "report"}
    expected_pairs = expected_traces & expected_reports
    roots = {}
    for row in extracted:
        parts = row["path"].split("/")
        if row["kind"] == "trace":
            if len(parts) < 3 or parts[-3] != "experiment_traces":
                continue
            prefix, run_id = parts[:-3], parts[-1][:-5]
        else:
            prefix, run_id = parts[:-2], parts[-2]
        root = "/".join(prefix) or "."
        groups = roots.setdefault(root, {"trace": set(), "report": set()})
        groups[row["kind"]].add(run_id)
    return [
        {"relative_output_root": root,
         "observed_trace_count": len(groups["trace"]),
         "observed_report_count": len(groups["report"]),
         "observed_pair_count": len(groups["trace"] & groups["report"] & expected_pairs),
         "expected_pair_count": len(expected_pairs),
         "unpaired_trace_run_ids": sorted(groups["trace"] - groups["report"]),
         "unpaired_report_run_ids": sorted(groups["report"] - groups["trace"]),
         "observed_pair_run_ids": sorted(groups["trace"] & groups["report"] & expected_pairs)}
        for root, groups in sorted(roots.items())
    ]


def discover(
    root: Path, max_entries: int = DEFAULT_ENTRIES, *,
    extracted_targets: dict[tuple[str, str], str] | None = None,
) -> dict:
    if type(max_entries) is not int or not 1 <= max_entries <= MAX_ENTRIES:
        raise ValueError("invalid entry budget")
    if not root.is_absolute() or ".." in root.parts or root == root.parent:
        raise ValueError("provide an absolute, non-root backup directory")
    for ancestor in (*reversed(root.parents), root):
        info = ancestor.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("backup root and ancestors must be real directories")
    device = info.st_dev
    started = datetime.now(timezone.utc).isoformat()
    pending = [(root, _directory_generation(info))]
    scanned = []
    candidates, errors, extracted, relocated_traces = [], [], [], []
    # A flattened backup may retain the exact historical run-ID filename
    # but lose its variant directory. Keep this weaker match separate.
    trace_suffix_by_name = {
        suffix[1]: "/".join(suffix)
        for suffix, kind in (extracted_targets or {}).items()
        if kind == "trace"
    }
    observed_suffixes = dict.fromkeys(extracted_targets or {}, 0)
    excluded = dict(link_or_reparse=0, other_device=0, special_file=0)
    visited = 0
    limited = False
    partial_directory = None
    while pending and not limited:
        directory, expected_generation = pending.pop()
        try:
            current = directory.lstat()
            if (_linked(current) or not stat.S_ISDIR(current.st_mode)
                    or _directory_generation(current) != expected_generation):
                errors.append({"path": directory.relative_to(root).as_posix(),
                               "errno": None, "reason": "directory_changed"})
                continue
            scanned.append((directory, expected_generation))
            with os.scandir(directory) as entries:
                for entry in entries:
                    if visited == max_entries:
                        limited = True
                        partial_directory = directory.relative_to(root).as_posix()
                        break
                    visited += 1
                    path = Path(entry.path)
                    relative = path.relative_to(root).as_posix()
                    try:
                        metadata = entry.stat(follow_symlinks=False)
                    except OSError as exc:
                        errors.append({"path": relative, "errno": exc.errno})
                        continue
                    if _linked(metadata):
                        excluded["link_or_reparse"] += 1
                    elif metadata.st_dev != device:
                        excluded["other_device"] += 1
                    elif stat.S_ISDIR(metadata.st_mode):
                        pending.append((path, _directory_generation(metadata)))
                    elif stat.S_ISREG(metadata.st_mode):
                        if extracted_targets is not None:
                            suffix = (path.parent.name, path.name)
                            kind = extracted_targets.get(suffix)
                            if kind is not None:
                                observed_suffixes[suffix] += 1
                                extracted.append({"path": relative, "size_bytes": metadata.st_size,
                                                  "kind": kind})
                            elif path.name in trace_suffix_by_name:
                                relocated_traces.append({
                                    "path": relative,
                                    "size_bytes": metadata.st_size,
                                    "expected_suffix": trace_suffix_by_name[path.name],
                                })
                        matches = []
                        for historical in (ORIGINAL, RECOVERED):
                            reasons = []
                            if metadata.st_size == historical["size_bytes"]:
                                reasons.append("recorded_size")
                            if historical["artifact_name"].casefold() in entry.name.casefold():
                                reasons.append("recorded_name")
                            if reasons:
                                matches.append({"role": historical["role"], "reasons": reasons})
                        if matches:
                            candidates.append({"path": relative, "size_bytes": metadata.st_size,
                                               "matches": matches})
                    else:
                        excluded["special_file"] += 1
        except OSError as exc:
            errors.append({"path": directory.relative_to(root).as_posix(), "errno": exc.errno})
    # A directory enumerated early may change while another subtree is scanned.
    # Reobserve every entered directory before claiming a complete search.
    # This is bounded by the entry budget plus the root; it is not a snapshot.
    for directory, expected_generation in scanned:
        relative = directory.relative_to(root).as_posix()
        try:
            current = directory.lstat()
            if (_linked(current) or not stat.S_ISDIR(current.st_mode)
                    or _directory_generation(current) != expected_generation):
                errors.append({"path": relative, "errno": None,
                               "reason": "directory_changed"})
        except OSError as exc:
            errors.append({"path": relative, "errno": exc.errno})
    receipt = {
        "schema_version": 3 if extracted_targets is None else 7,
        "scan_root": str(root),
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "complete_within_scope": not limited and not errors,
        "entry_budget_exhausted": limited,
        # The budget stop has consumed an unprocessed directory entry. The
        # partially enumerated directory must be rescanned, not resumed at
        # an assumed stable filesystem enumeration offset.
        "budget_frontier": {
            "partially_enumerated_directory": partial_directory,
            "queued_unentered_directories": sorted(
                path.relative_to(root).as_posix() for path, _ in pending
            ),
        },
        "entry_budget": max_entries,
        "entries_observed": visited,
        "excluded": excluded,
        "errors": sorted(errors, key=lambda row: row["path"]),
        "candidates": sorted(candidates, key=lambda row: row["path"]),
        "interpretation": "Metadata candidates only; no candidate bytes read or authenticated.",
    }
    if extracted_targets is not None:
        receipt["extracted_expected_suffix_count"] = len(extracted_targets)
        receipt["extracted_candidates"] = sorted(extracted, key=lambda row: row["path"])
        receipt["relocated_trace_candidates"] = sorted(
            relocated_traces, key=lambda row: row["path"]
        )
        # Duplicate backup copies cannot satisfy additional historical targets.
        # Zero means not observed in this scope, even if the scan was partial.
        receipt["extracted_observed_suffix_count"] = sum(
            count > 0 for count in observed_suffixes.values()
        )
        receipt["extracted_target_coverage"] = [
            {"suffix": "/".join(suffix), "kind": kind,
             "observed_copy_count": observed_suffixes[suffix]}
            for suffix, kind in sorted(extracted_targets.items())
        ]
        receipt["extracted_layout_coverage"] = _layout_coverage(extracted, extracted_targets)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--max-entries", type=int, default=DEFAULT_ENTRIES)
    parser.add_argument("--include-extracted", action="store_true",
                        help="also locate exact published trace/report path suffixes")
    args = parser.parse_args()
    try:
        targets = _published_extracted_targets() if args.include_extracted else None
        receipt = discover(args.root, args.max_entries, extracted_targets=targets)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Backup search could not start: {exc}\n")
    print(json.dumps(receipt, ensure_ascii=True, indent=2))
    return 0 if receipt["complete_within_scope"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
