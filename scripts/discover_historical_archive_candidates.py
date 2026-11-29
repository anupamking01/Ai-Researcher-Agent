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


def discover(root: Path, max_entries: int = DEFAULT_ENTRIES) -> dict:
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
    pending = [root]
    candidates, errors = [], []
    excluded = dict(link_or_reparse=0, other_device=0, special_file=0)
    visited = 0
    limited = False
    while pending and not limited:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if visited == max_entries:
                        limited = True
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
                        pending.append(path)
                    elif stat.S_ISREG(metadata.st_mode):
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
    return {
        "schema_version": 1,
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "complete_within_scope": not limited and not errors,
        "entry_budget_exhausted": limited,
        "entry_budget": max_entries,
        "entries_observed": visited,
        "excluded": excluded,
        "errors": sorted(errors, key=lambda row: row["path"]),
        "candidates": sorted(candidates, key=lambda row: row["path"]),
        "interpretation": "Metadata candidates only; no ZIP bytes read or authenticated.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--max-entries", type=int, default=DEFAULT_ENTRIES)
    args = parser.parse_args()
    try:
        receipt = discover(args.root, args.max_entries)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Backup search could not start: {exc}\n")
    print(json.dumps(receipt, ensure_ascii=True, indent=2))
    return 0 if receipt["complete_within_scope"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
