"""Verify a human-evaluation packet and coordinator blinding key.

This coordinator-side verifier checks that packet.jsonl, ratings_template.csv,
blinding_key.csv, the frozen task manifest, persisted traces, and Markdown
reports still agree with the packet manifest. It does not read human ratings,
compute treatment outcomes, or modify research artifacts.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import stat
from pathlib import Path

from scripts import build_human_eval_packet as build


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = build.DEFAULT_OUTPUT_ROOT
DEFAULT_TASK_MANIFEST = build.DEFAULT_TASK_MANIFEST
KEY_FIELDS = (
    "blind_id",
    "variant_id",
    "task_id",
    "run_id",
    "trace_path",
    "report_path",
)


def _require_regular_file(path: Path, *, label: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{label} must be a regular file: {path}")
    return build._read_regular_file_captured(path, label=label)


def _file_generation(path: Path, *, label: str) -> tuple[int, ...]:
    """Observe the current regular-file generation without following a leaf link."""
    try:
        entry = os.stat(path, follow_symlinks=False)
    except OSError as exc:
        raise ValueError(f"packet evidence changed during verification: {label}") from exc
    if not stat.S_ISREG(entry.st_mode):
        raise ValueError(f"packet evidence changed during verification: {label}")
    return (
        entry.st_dev, entry.st_ino, entry.st_mode, entry.st_size,
        entry.st_mtime_ns, entry.st_ctime_ns, entry.st_nlink,
    )


def _capture_window_file(
    path: Path,
    *,
    label: str,
    snapshots: dict,
) -> bytes:
    """Pin a file generation and its exact bytes for the full verification pass."""
    path = Path(os.path.abspath(path))
    before = _file_generation(path, label=label)
    content = _require_regular_file(path, label=label)
    after = _file_generation(path, label=label)
    if before != after:
        raise ValueError(f"packet evidence changed during verification: {label}")
    receipt = (after, build._byte_fingerprint(content))
    if path in snapshots and snapshots[path] != receipt:
        raise ValueError(f"packet evidence changed during verification: {label}")
    snapshots[path] = receipt
    return content


def _require_private_coordinator_generations(snapshots: dict, output_root: Path) -> None:
    """Only certify blinding secrets whose captured file modes remain private.

    Read permissions and link count from the same generation already pinned
    alongside the verified bytes, rather than a separate pathname check.
    A hard-linked private file can be shared through an unexpected alias.
    The final full-window recheck rejects any later mode or inode change.
    """
    for filename in sorted(build.COORDINATOR_PRIVATE_ARTIFACTS):
        path = Path(os.path.abspath(output_root / filename))
        captured = snapshots.get(path)
        if captured is None:
            raise ValueError(f"coordinator-only artifact was not captured: {filename}")
        generation, _ = captured
        if stat.S_IMODE(generation[2]) & 0o077:
            raise ValueError(
                f"coordinator-only artifact permissions are unsafe: {filename}; "
                "a byte-valid packet is not proof that blinding secrets were protected"
            )
        if generation[6] != 1:
            raise ValueError(
                f"coordinator-only artifact is hard-linked: {filename}; "
                "blinding secrets must have exclusive local file identity"
            )


def _recheck_window_files(snapshots: dict) -> None:
    """Refuse a PASS if any previously checked input drifted in the meantime."""
    for path, (generation, fingerprint) in snapshots.items():
        label = str(path)
        if _file_generation(path, label=label) != generation:
            raise ValueError(f"packet evidence changed during verification: {label}")
        content = _require_regular_file(path, label=label)
        if (
            build._byte_fingerprint(content) != fingerprint
            or _file_generation(path, label=label) != generation
        ):
            raise ValueError(f"packet evidence changed during verification: {label}")


def _load_json_object(content: bytes, *, label: str) -> dict:
    return build._load_json_object(content, label=label)


def _fingerprint(content: bytes, *, path: str) -> dict:
    return {"path": path, **build._byte_fingerprint(content)}


def _contract_equal(actual, expected) -> bool:
    """Compare JSON contracts without Python's bool/int/float coercion."""
    if type(expected) is dict:
        return (
            type(actual) is dict
            and actual.keys() == expected.keys()
            and all(_contract_equal(actual[key], value) for key, value in expected.items())
        )
    if type(expected) is list:
        return (
            type(actual) is list
            and len(actual) == len(expected)
            and all(_contract_equal(a, e) for a, e in zip(actual, expected))
        )
    if type(expected) in (bool, int, float):
        return type(actual) is type(expected) and actual == expected
    return actual == expected


def _require_equal(actual, expected, *, label: str) -> None:
    if not _contract_equal(actual, expected):
        raise ValueError(f"{label} mismatch: expected {expected!r}, got {actual!r}")


def _read_csv(content: bytes, *, fields: tuple[str, ...], label: str) -> list[dict]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} is not valid UTF-8") from exc

    # DictReader silently skips physical blank lines, and its permissive
    # default accepts ambiguous quoting. A rehashed coordinator manifest
    # must not turn those unaccounted bytes into an apparently clean packet.
    # These machine-generated mapping/template CSVs have one physical record
    # per row; unlike genuine annotator notes, they need no multiline cells.
    if any(not line.strip() for line in text.splitlines()):
        raise ValueError(f"{label} contains a blank physical CSV record")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    try:
        fieldnames = reader.fieldnames or []
    except csv.Error as exc:
        raise ValueError(f"{label} contains malformed CSV header: {exc}") from exc
    if reader.line_num != 1:
        raise ValueError(f"{label} contains a multiline CSV header")
    duplicates = sorted({name for name in fieldnames if fieldnames.count(name) > 1})
    if duplicates:
        raise ValueError(f"{label} has duplicate columns: {duplicates}")
    if fieldnames != list(fields):
        raise ValueError(
            f"{label} schema mismatch: expected {list(fields)!r}, got {fieldnames!r}"
        )

    rows = []
    previous_line = reader.line_num
    try:
        for raw in reader:
            if reader.line_num != previous_line + 1:
                raise ValueError(f"{label} contains a multiline CSV record")
            previous_line = reader.line_num
            if None in raw:
                raise ValueError(f"{label} contains extra fields")
            missing = [name for name, value in raw.items() if value is None]
            if missing:
                raise ValueError(f"{label} contains missing fields: {missing}")
            rows.append({name: str(raw[name]) for name in fields})
    except csv.Error as exc:
        raise ValueError(f"{label} contains malformed CSV quoting: {exc}") from exc
    return rows


def _read_unscored_template(content: bytes, *, label: str) -> list[dict]:
    """Validate generated template cells, without normalizing delivered values."""
    rows = _read_csv(content, fields=build.RATING_FIELDS, label=label)
    if not rows:
        raise ValueError(f"{label} contains no rows")
    for row in rows:
        blind_id = row["blind_id"]
        if not blind_id or blind_id != blind_id.strip():
            raise ValueError(f"{label} blind_id must be non-empty, already-trimmed text")
        if any(value != "" for name, value in row.items() if name != "blind_id"):
            raise ValueError(f"{label} must remain unscored; non-ID cells must be empty")
    return rows


def _read_packet(content: bytes, *, task_manifest: dict) -> list[dict]:
    try:
        packet_text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("packet.jsonl is not valid UTF-8") from exc

    # The create-only packet builder emits one JSON object per LF-delimited
    # line, with a final LF. splitlines() and skip-empty would silently
    # accept unaccounted blank records even after coherent manifest rehashing.
    # Require the original generator's physical-record envelope before parsing.
    if not packet_text.endswith("\n") or "\r" in packet_text:
        raise ValueError("packet.jsonl requires LF-terminated physical records")
    lines = packet_text[:-1].split("\n")
    if any(not raw.strip() for raw in lines):
        raise ValueError("packet.jsonl contains a blank physical record")

    rows = []
    seen = set()
    required = {"blind_id", "task_id", "question", "report_markdown"}
    for line_number, raw in enumerate(lines, start=1):
        row = _load_json_object(
            raw.encode("utf-8"), label=f"packet.jsonl line {line_number}"
        )
        # Re-serialization must reproduce the generator's exact canonical
        # record bytes. A self-consistently rehashed packet must not gain
        # alternate whitespace, encoding or record-boundary interpretations.
        if raw != json.dumps(row, ensure_ascii=False, sort_keys=True):
            raise ValueError(
                f"packet.jsonl line {line_number} is not canonical generator JSON"
            )
        if not isinstance(row, dict) or set(row) != required:
            raise ValueError(
                f"packet.jsonl line {line_number} schema must be exactly {sorted(required)}"
            )
        # The builder emits already-trimmed strings. Normalizing candidate
        # values here could certify different annotator-facing content (e.g.
        # leading Markdown indentation) or stringify nested JSON. Compare
        # the actual text to the source, not a repaired representation.
        for field in sorted(required):
            value = row[field]
            if type(value) is not str or not value or value != value.strip():
                raise ValueError(
                    f"packet.jsonl line {line_number} {field} must be "
                    "non-empty, already-trimmed text"
                )
        blind_id = row["blind_id"]
        task_id = row["task_id"]
        question = row["question"]
        report_markdown = row["report_markdown"]
        if not blind_id or blind_id in seen:
            raise ValueError(f"packet.jsonl has missing/duplicate blind_id {blind_id!r}")
        seen.add(blind_id)
        expected_question = task_manifest["tasks"].get(task_id)
        if expected_question is None:
            raise ValueError(f"packet.jsonl contains unexpected task {task_id!r}")
        if question != expected_question:
            raise ValueError(f"packet question drift for {blind_id}/{task_id}")
        if not report_markdown:
            raise ValueError(f"packet report is empty for {blind_id}/{task_id}")
        rows.append(
            {
                "blind_id": blind_id,
                "task_id": task_id,
                "question": question,
                "report_markdown": report_markdown,
            }
        )
    if not rows:
        raise ValueError("packet.jsonl contains no reports")
    build.validate_annotator_facing_content(rows, label="packet.jsonl")
    return rows


def _repo_file(repo_root: Path, relative_path: str, *, label: str) -> Path:
    relative = Path(str(relative_path))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"{label} must be a repository-relative path: {relative_path!r}")
    root = repo_root.resolve()
    # Resolve only after rejecting links in every path segment. Checking
    # is_symlink() on the resolved path would silently accept linked traces.
    for depth in range(1, len(relative.parts) + 1):
        segment = root.joinpath(*relative.parts[:depth])
        if segment.is_symlink():
            raise ValueError(f"{label} must not traverse a symbolic link: {segment}")
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"{label} escapes repository root: {relative_path!r}")
    if candidate.is_symlink() or not candidate.is_file():
        raise ValueError(f"{label} must resolve to a regular file: {candidate}")
    return candidate


def _trace_source_inventory(trace_root: Path, *, n_tasks: int) -> frozenset[Path]:
    """Enumerate every treatment trace, not just rows selected by the key."""
    if trace_root.is_symlink() or not trace_root.is_dir():
        raise ValueError(f"experiment trace root must be a real directory: {trace_root}")
    return frozenset(
        build._enumerate_trace_sources(trace_root, n_tasks=n_tasks)
    )


def _verify_seeded_blinding_order(seed, packet_rows, key_rows, template_blind_ids):
    """Validate the exact seed-derived blinding assignment, independent of hashes."""
    expected_ids = [f"H{n:03d}" for n in range(1, len(key_rows) + 1)]
    _require_equal([row["blind_id"].strip() for row in key_rows], expected_ids,
                   label="key blind-ID sequence")
    _require_equal([row["blind_id"] for row in packet_rows], expected_ids,
                   label="packet blind-ID order")
    _require_equal(template_blind_ids, expected_ids,
                   label="ratings-template blind-ID order")

    def identity(row):
        return (row["task_id"].strip(), row["variant_id"].strip(), row["run_id"].strip())

    expected_order = sorted(key_rows, key=identity)
    random.Random(seed).shuffle(expected_order)
    _require_equal([identity(row) for row in key_rows],
                   [identity(row) for row in expected_order],
                   label="seed-derived blinding mapping")



def _require_original_evaluator_run_ids(
    key_rows: list[dict], *, repo_root: Path, snapshots: dict
) -> None:
    """Independently bind the coordinator key to pinned evaluated executions.

    A locally coherent packet and source manifest can still substitute runs.
    This production-only gate uses the exact canonical evaluator CSV bytes,
    rechecked with all other evidence through the end of verification.
    """
    from scripts import verify_human_eval_automated_run_lineage as lineage

    cells = {
        (variant, task)
        for variant in lineage.VARIANTS
        for task in lineage.TASKS
    }
    key_by_cell = lineage._matrix(
        key_rows,
        label="coordinator blinding key",
        expected_cells=cells,
        run_identity=True,
    )
    evaluator_path = Path(repo_root).resolve() / lineage.SUPPORT_REL
    evaluator_bytes = _capture_window_file(
        evaluator_path,
        label="published frozen post-hoc evaluator CSV",
        snapshots=snapshots,
    )
    if hashlib.sha256(evaluator_bytes).hexdigest() != build.PUBLISHED_EVALUATOR_CSV_SHA256:
        raise ValueError(
            "published evaluator CSV fingerprint mismatch; "
            "do not re-pin a changed run-identity table"
        )
    evaluator_by_cell = lineage._matrix(
        lineage._read_study_csv(evaluator_bytes, path=evaluator_path),
        label="published frozen evaluator run identities",
        expected_cells=cells,
        run_identity=True,
    )
    for variant, task_id in sorted(cells):
        if key_by_cell[(variant, task_id)]["run_id"] != evaluator_by_cell[
            (variant, task_id)
        ]["run_id"]:
            raise ValueError(
                "production packet verification run identity differs from "
                f"published evaluator for {variant}/{task_id}"
            )

def verify_packet(
    *,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    task_manifest_path: Path = DEFAULT_TASK_MANIFEST,
    repo_root: Path = REPO_ROOT,
    require_original_sources: bool = False,
) -> dict:
    """Verify packet/key provenance without reading any human rating files.

    The CLI always enforces historical task/evaluator source pins. Direct API
    callers opt in for genuine packets; the default permits synthetic fixtures
    without claiming their source histories are independently anchored.
    """
    output_root = Path(output_root)
    task_manifest_path = Path(task_manifest_path)
    repo_root = Path(repo_root)

    build.require_loaded_content_validator_unchanged(operation="packet verification")

    if output_root.is_symlink() or not output_root.is_dir():
        raise ValueError(f"human-evaluation output root must be a regular directory: {output_root}")

    snapshots = {}
    manifest_content = _capture_window_file(
        output_root / "manifest.json", label="packet manifest", snapshots=snapshots
    )
    manifest = _load_json_object(manifest_content, label="packet manifest")
    task_content = _capture_window_file(
        task_manifest_path, label="frozen task manifest", snapshots=snapshots
    )
    task_manifest = build._load_task_manifest(task_manifest_path)
    _require_equal(
        build._byte_fingerprint(task_content),
        {"bytes": task_manifest["bytes"], "sha256": task_manifest["sha256"]},
        label="frozen task manifest capture",
    )

    if require_original_sources:
        build._require_original_treatment_task_source(task_manifest)

    _require_equal(set(manifest), build.MANIFEST_FIELDS, label="packet manifest schema")
    _require_equal(manifest.get("schema_version"), 2, label="packet manifest schema_version")
    _require_equal(manifest.get("study_id"), "budget-main-v1", label="packet manifest study_id")
    _require_equal(manifest.get("task_set_id"), task_manifest["task_set_id"], label="task_set_id")
    _require_equal(manifest.get("variants"), list(build.EXPECTED_VARIANTS), label="variant contract")
    if type(manifest.get("blind_seed")) is not int:
        raise ValueError("packet manifest blind_seed must be an integer")
    # The original protocol published 20260915 as its fixed shuffle seed.
    # With a public cell order, a packet using that seed is reproducibly
    # unblinded without the private key. Byte-consistent inputs are NOT enough
    # to make such a packet safe for human distribution.
    seed = manifest["blind_seed"]
    if not 0 <= seed < (1 << build.BLINDING_SEED_BITS):
        raise ValueError("packet manifest blind_seed is outside the 256-bit domain")
    if seed == 20260915:
        raise ValueError(
            "packet manifest uses publicly disclosed legacy fixed seed 20260915; "
            "the treatment mapping is recoverable and the packet must not be distributed"
        )

    expected_task_entry = {
        "name": task_manifest_path.name,
        "bytes": task_manifest["bytes"],
        "sha256": task_manifest["sha256"],
        "n_tasks": len(task_manifest["tasks"]),
    }
    _require_equal(manifest.get("task_manifest"), expected_task_entry, label="task-manifest provenance")

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        raise ValueError(
            "packet manifest lacks artifact fingerprints; rebuild the deterministic packet "
            "before distributing it for human annotation"
        )
    _require_equal(set(artifacts), build.ARTIFACT_KEYS, label="artifact table schema")

    filenames = {
        "packet": "packet.jsonl",
        "ratings_template": "ratings_template.csv",
        "blinding_key": "blinding_key.csv",
    }
    contents = {}
    for key, filename in filenames.items():
        _require_equal(manifest.get(key), filename, label=f"{key} filename")
        artifact_content = _capture_window_file(
            output_root / filename, label=key, snapshots=snapshots
        )
        contents[key] = artifact_content
        _require_equal(
            artifacts.get(key),
            _fingerprint(artifact_content, path=filename),
            label=f"{key} fingerprint",
        )

    _require_equal(
        manifest.get("blinding_note"), build.BLINDING_NOTE, label="blinding notice"
    )
    _require_equal(
        manifest.get("content_validator"),
        build.content_validator_source_contract(),
        label="content validator source contract",
    )
    _require_equal(
        manifest.get("content_validator_runtime"),
        build.content_validator_runtime_contract(),
        label="content validator runtime contract",
    )

    packet_rows = _read_packet(contents["packet"], task_manifest=task_manifest)
    packet_by_blind = {row["blind_id"]: row for row in packet_rows}
    packet_blind_ids = set(packet_by_blind)

    key_rows = _read_csv(contents["blinding_key"], fields=KEY_FIELDS, label="blinding_key.csv")
    key_blind_ids = [row["blind_id"].strip() for row in key_rows]
    if any(not value for value in key_blind_ids) or len(set(key_blind_ids)) != len(key_blind_ids):
        raise ValueError("blinding_key.csv must contain one unique non-empty blind_id per row")
    _require_equal(set(key_blind_ids), packet_blind_ids, label="key/packet blind-id coverage")
    if require_original_sources:
        _require_original_evaluator_run_ids(
            key_rows, repo_root=repo_root, snapshots=snapshots
        )

    source_artifacts = manifest.get("source_artifacts")
    if not isinstance(source_artifacts, list):
        raise ValueError(
            "packet manifest source_artifacts must be a list; rebuild the deterministic "
            "packet before distributing it for human annotation"
        )
    if any(not isinstance(entry, dict) for entry in source_artifacts):
        raise ValueError("packet manifest source_artifacts entries must be objects")
    _require_equal(
        [entry.get("blind_id") for entry in source_artifacts],
        key_blind_ids,
        label="source_artifacts/key blind-ID sequence",
    )
    source_by_blind = {entry["blind_id"]: entry for entry in source_artifacts}

    # Verify the whole recovered trace tree, not just the selected key rows.
    # A complete-looking packet and valid per-row hashes can omit extras.
    trace_root = repo_root.resolve() / "outputs" / "experiment_traces"
    initial_trace_paths = _trace_source_inventory(
        trace_root, n_tasks=len(task_manifest["tasks"])
    )
    selected_trace_paths = set()
    seen_cells = set()
    seen_run_ids = set()
    # The builder rejects hard-linked reports across independent run IDs.
    # Recheck that invariant here, even for byte-identical packet sources.
    seen_report_inodes: dict[tuple[int, int], tuple[str, str]] = {}
    variants_by_task = {task_id: set() for task_id in task_manifest["tasks"]}
    for row in key_rows:
        blind_id = row["blind_id"].strip()
        variant_id = row["variant_id"].strip()
        task_id = row["task_id"].strip()
        run_id = row["run_id"]
        if not run_id or run_id != run_id.strip():
            raise ValueError(f"invalid coordinator run_id for {blind_id}")
        if run_id in seen_run_ids:
            raise ValueError(f"duplicate experiment run_id in blinding key: {run_id!r}")
        seen_run_ids.add(run_id)
        if variant_id not in build.EXPECTED_VARIANTS:
            raise ValueError(f"unexpected key variant {variant_id!r} for {blind_id}")
        if task_id != packet_by_blind[blind_id]["task_id"]:
            raise ValueError(f"key task does not match packet for {blind_id}")
        if not run_id or not row["trace_path"].strip() or not row["report_path"].strip():
            raise ValueError(f"key source provenance is incomplete for {blind_id}")

        cell = (variant_id, task_id)
        if cell in seen_cells:
            raise ValueError(f"duplicate treatment/task mapping in blinding key: {cell}")
        seen_cells.add(cell)
        variants_by_task.setdefault(task_id, set()).add(variant_id)

        expected_trace = (
            Path("outputs") / "experiment_traces" / variant_id / f"{run_id}.json"
        )
        if Path(row["trace_path"]) != expected_trace:
            raise ValueError(f"trace source mapping does not match variant/run for {blind_id}")
        trace_path = _repo_file(repo_root, row["trace_path"], label=f"trace for {blind_id}")
        selected_trace_paths.add(trace_path)
        trace_content = _capture_window_file(
            trace_path, label=f"trace for {blind_id}", snapshots=snapshots
        )
        source_entry = source_by_blind[blind_id]
        _require_equal(
            set(source_entry), {"blind_id", "trace", "report"},
            label=f"source_artifacts schema for {blind_id}",
        )
        trace_payload = _load_json_object(trace_content, label=f"trace for {blind_id}")
        experiment, trace = build._validated_trace_sections(
            trace_payload,
            trace_path=trace_path,
        )
        observed_variant = build._consistent_trace_identity(
            experiment, trace, "variant_id", trace_path=trace_path
        )
        observed_task = build._consistent_trace_identity(
            experiment, trace, "task_id", trace_path=trace_path
        )
        observed_task_set = build._consistent_trace_identity(
            experiment, trace, "task_set_id", trace_path=trace_path
        )
        # The builder requires an explicit execution ID. Verifying a frozen
        # packet must not reconstitute an absent or altered ID from its filename:
        # a rehashed source manifest does not certify anonymous evidence.
        observed_run = trace.get("run_id")
        if (
            type(observed_run) is not str
            or not observed_run
            or observed_run != run_id
            or observed_run != trace_path.stem
        ):
            raise ValueError(
                f"trace run_id for {blind_id} requires explicit run_id "
                "matching filename and coordinator mapping"
            )
        _require_equal(observed_variant, variant_id, label=f"trace variant for {blind_id}")
        _require_equal(observed_task, task_id, label=f"trace task for {blind_id}")
        _require_equal(
            observed_task_set,
            task_manifest["task_set_id"],
            label=f"trace task_set_id for {blind_id}",
        )
        # Only JSON boolean true proves completion. Strings such as "false"
        # and numeric 1 are truthy in Python but are not completion records.
        if trace.get("completed") is not True:
            raise ValueError(f"trace completed for {blind_id} must be JSON boolean true")
        _require_equal(
            str(trace.get("question") or "").strip(),
            packet_by_blind[blind_id]["question"],
            label=f"trace question for {blind_id}",
        )

        try:
            expected_report = build._resolve_report_markdown(
                repo_root / "outputs" / "experiment_traces",
                str(trace.get("report_path") or ""),
                run_id=run_id,
            )
        except FileNotFoundError as exc:
            raise ValueError(f"report for {blind_id} must resolve to a regular file") from exc
        _require_equal(
            source_entry["trace"],
            build._byte_fingerprint(trace_content),
            label=f"source trace fingerprint for {blind_id}",
        )
        report_path = _repo_file(repo_root, row["report_path"], label=f"report for {blind_id}")
        _require_equal(
            report_path, expected_report.resolve(), label=f"report source mapping for {blind_id}"
        )
        report_content = _capture_window_file(
            report_path, label=f"report for {blind_id}", snapshots=snapshots
        )
        # Use the generation already bound to the captured report bytes.
        # A separate stat here would reopen a pathname-substitution window.
        report_generation, _ = snapshots[Path(os.path.abspath(report_path))]
        report_inode = report_generation[:2]
        previous_cell = seen_report_inodes.get(report_inode)
        if previous_cell is not None:
            raise ValueError(
                "Same Markdown report inode reused across treatment/task cells: "
                f"{previous_cell!r} and {cell!r}"
            )
        seen_report_inodes[report_inode] = cell
        try:
            report_text = report_content.decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise ValueError(f"report for {blind_id} is not valid UTF-8") from exc
        _require_equal(
            report_text,
            packet_by_blind[blind_id]["report_markdown"],
            label=f"report content for {blind_id}",
        )
        _require_equal(
            source_entry["report"],
            build._byte_fingerprint(report_content),
            label=f"source report fingerprint for {blind_id}",
        )

    _require_equal(
        frozenset(selected_trace_paths),
        initial_trace_paths,
        label="complete trace-source inventory",
    )
    expected_variants = set(build.EXPECTED_VARIANTS)
    for task_id in sorted(task_manifest["tasks"]):
        _require_equal(
            variants_by_task.get(task_id, set()),
            expected_variants,
            label=f"variant coverage for {task_id}",
        )

    template_rows = _read_unscored_template(
        contents["ratings_template"], label="ratings_template.csv",
    )
    template_blind_ids = [row["blind_id"] for row in template_rows]
    if len(set(template_blind_ids)) != len(template_blind_ids):
        raise ValueError("ratings_template.csv contains duplicate blind IDs")
    _require_equal(set(template_blind_ids), packet_blind_ids, label="template/packet blind-id coverage")

    _verify_seeded_blinding_order(manifest["blind_seed"], packet_rows, key_rows, template_blind_ids)

    _require_equal(manifest.get("n_reports"), len(packet_rows), label="packet report count")
    _require_equal(
        manifest.get("n_tasks"),
        len({row["task_id"] for row in packet_rows}),
        label="packet task count",
    )
    _require_equal(
        set(row["task_id"] for row in packet_rows),
        set(task_manifest["tasks"]),
        label="task coverage",
    )
    build.require_loaded_content_validator_unchanged(operation="packet verification")
    # Capture-time file checks alone cannot detect an earlier artifact being
    # replaced while a later source is under review. Revisit every generation
    # before issuing a successful independent provenance receipt.
    _require_private_coordinator_generations(snapshots, output_root)
    _recheck_window_files(snapshots)
    # An unexpected file inserted after the initial census must not escape
    # the final window simply because its name was never selected.
    _require_equal(
        _trace_source_inventory(trace_root, n_tasks=len(task_manifest["tasks"])),
        initial_trace_paths,
        label="trace-source inventory changed during verification",
    )

    return {
        "schema_version": 1,
        "study_id": "budget-main-v1",
        "status": "human_eval_packet_verified",
        "blinding_key_checked": True,
        "human_ratings_read": False,
        "original_task_and_evaluator_run_pins_checked": require_original_sources,
        "historical_trace_report_authenticity_verified": False,
        "n_reports": len(packet_rows),
        "n_tasks": len(task_manifest["tasks"]),
        "n_variants": len(build.EXPECTED_VARIANTS),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--task-manifest", type=Path, default=DEFAULT_TASK_MANIFEST)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()
    try:
        receipt = verify_packet(
            output_root=args.output_root,
            task_manifest_path=args.task_manifest,
            repo_root=args.repo_root,
            require_original_sources=True,
        )
    except (OSError, ValueError) as exc:
        raise SystemExit(f"HUMAN EVAL PACKET VERIFY: FAIL: {exc}") from exc

    print(json.dumps(receipt, indent=2, sort_keys=True))
    print("HUMAN EVAL PACKET VERIFY: PASS (no human ratings read)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
