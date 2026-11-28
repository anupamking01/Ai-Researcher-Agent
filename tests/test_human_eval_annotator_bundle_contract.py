"""Synthetic fail-closed contracts for standalone annotator-bundle distribution.

All files are synthetic; no treatment traces or real ratings are used.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from scripts import export_human_eval_annotator_bundle as exporter



def test_standalone_bundle_accepts_nested_real_directory(tmp_path):
    parent = tmp_path / "actual" / "nested"
    parent.mkdir(parents=True)
    root = _write_bundle(parent / "bundle", _rows())
    assert exporter.verify_annotator_bundle(root)["n_reports"] == 2


def test_standalone_bundle_rejects_indirect_symlink_ancestor(tmp_path):
    """Leaf directory may be real while an earlier ancestor redirects it."""
    parent = tmp_path / "actual" / "nested"
    parent.mkdir(parents=True)
    _write_bundle(parent / "bundle", _rows())
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path / "actual", target_is_directory=True)
    with pytest.raises(ValueError, match="without symlink ancestors"):
        exporter.verify_annotator_bundle(alias / "nested" / "bundle")


def test_standalone_bundle_rejects_redirect_after_final_byte_replay(
    tmp_path, monkeypatch
):
    """Even byte-identical files cannot justify an ancestor-path redirect."""
    parent = tmp_path / "actual"
    nested = parent / "nested"
    nested.mkdir(parents=True)
    root = _write_bundle(nested / "bundle", _rows())
    original_check = exporter._require_annotator_verification_window_unchanged

    def redirect_after_success(*args, **kwargs):
        original_check(*args, **kwargs)
        renamed = tmp_path / "relocated"
        parent.rename(renamed)
        parent.symlink_to(renamed, target_is_directory=True)

    monkeypatch.setattr(
        exporter, "_require_annotator_verification_window_unchanged",
        redirect_after_success,
    )
    with pytest.raises(ValueError, match="ancestor directory changed"):
        exporter.verify_annotator_bundle(root)


def test_default_output_name_tracks_manifest_schema():
    assert exporter.DEFAULT_OUTPUT_ROOT.name == "annotator-bundle-v2"


def _write_bundle(root: Path, packet_rows: list[dict], *, template_ids=None, n_reports=None) -> Path:
    root.mkdir()
    packet_bytes = (
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in packet_rows)
        + "\n"
    ).encode("utf-8")
    (root / "packet.jsonl").write_bytes(packet_bytes)

    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(exporter.build.RATING_FIELDS))
    writer.writeheader()
    for blind_id in (template_ids if template_ids is not None else [row["blind_id"] for row in packet_rows]):
        writer.writerow({"blind_id": str(blind_id)})
    template_bytes = output.getvalue().encode("utf-8")
    (root / "ratings_template.csv").write_bytes(template_bytes)
    guide_bytes = exporter.DEFAULT_ANNOTATOR_GUIDE.read_bytes()
    (root / "annotator_instructions.md").write_bytes(guide_bytes)
    manifest = {
        "schema_version": 2,
        "study_id": "budget-main-v1",
        "status": "human_eval_annotator_distribution",
        "coordinator_artifacts_included": False,
        "presentation_order": "canonical",
        "n_reports": len(packet_rows) if n_reports is None else n_reports,
        "content_validator": exporter._content_validator_source_contract(),
        "content_validator_runtime": (
            exporter.build.content_validator_runtime_contract()
        ),
        "artifacts": {
            "packet": {"path": "packet.jsonl", **exporter._fingerprint(packet_bytes)},
            "ratings_template": {"path": "ratings_template.csv", **exporter._fingerprint(template_bytes)},
            "annotator_instructions": {
                "path": "annotator_instructions.md",
                **exporter._fingerprint(guide_bytes),
            },
        },
    }
    (root / "annotator_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return root


def _rows():
    return [
        {"blind_id": "H001", "task_id": "main-01", "question": "Synthetic question?",
         "report_markdown": "# Synthetic report"},
        {"blind_id": "H002", "task_id": "main-02", "question": "Other synthetic question?",
         "report_markdown": "# Second synthetic report"},
    ]


def _rehash_packet(root: Path, packet_bytes: bytes) -> None:
    (root / "packet.jsonl").write_bytes(packet_bytes)
    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"]["packet"] = {
        "path": "packet.jsonl",
        **exporter._fingerprint(packet_bytes),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )



@pytest.mark.parametrize("field", ["question", "report_markdown"])
@pytest.mark.parametrize(
    "encoded_text",
    [
        "Evidence &#x202E; visibly reordered.",
        '[paper](https://example.test "Tooltip &#x2066; reordered")',
    ],
)
def test_standalone_bundle_rejects_rehashed_encoded_display_controls(
    tmp_path, field, encoded_text
):
    # The standalone auditor must reject semantic presentation hazards even
    # when the attacker can produce a self-consistent packet/manifest pair.
    rows = _rows()
    rows[0][field] = encoded_text
    root = _write_bundle(tmp_path / "bundle", rows)
    original_packet = (root / "packet.jsonl").read_bytes()
    with pytest.raises(ValueError, match="annotator-facing display-integrity risk"):
        exporter.verify_annotator_bundle(root)
    assert (root / "packet.jsonl").read_bytes() == original_packet


def test_standalone_bundle_accepts_valid_synthetic_packet(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    receipt = exporter.verify_annotator_bundle(root)
    assert receipt["n_reports"] == 2
    assert receipt["coordinator_artifacts_included"] is False
    assert receipt["annotator_guide_sha256"] == (
        exporter.FROZEN_ANNOTATOR_GUIDE_SHA256
    )


@pytest.mark.parametrize(
    "bad_id",
    [
        '=HYPERLINK("https://example.invalid","score")',
        "H001-P6V",
        "H０01",  # Visually confusable Unicode numeral, not an original ID.
    ],
)
def test_standalone_bundle_rejects_coherently_rehashed_unsafe_blind_id(
    tmp_path, bad_id
):
    rows = _rows()
    rows[0]["blind_id"] = bad_id
    root = _write_bundle(tmp_path / "bundle", rows)
    with pytest.raises(ValueError, match="blind_id is not a generated opaque ID"):
        exporter.verify_annotator_bundle(root)


@pytest.mark.parametrize(
    "bad_task_id",
    ["P6V", "main-99", "main-01 variant_id", "<img src=x>"],
)
def test_standalone_bundle_rejects_coherently_rehashed_unsafe_task_id(
    tmp_path, bad_task_id
):
    rows = _rows()
    rows[0]["task_id"] = bad_task_id
    root = _write_bundle(tmp_path / "bundle", rows)
    with pytest.raises(ValueError, match="task_id is not in the frozen VERA task set"):
        exporter.verify_annotator_bundle(root)


def test_standalone_bundle_enforces_generated_blind_id_sequence(tmp_path):
    rows = _rows()
    rows[1]["blind_id"] = "H003"
    root = _write_bundle(tmp_path / "bundle", rows)
    with pytest.raises(ValueError, match="generated presentation order"):
        exporter.verify_annotator_bundle(root)


def test_standalone_bundle_requires_declared_reverse_order(tmp_path):
    root = _write_bundle(tmp_path / "bundle", list(reversed(_rows())))
    with pytest.raises(ValueError, match="generated presentation order"):
        exporter.verify_annotator_bundle(root)

    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["presentation_order"] = "reverse"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    receipt = exporter.verify_annotator_bundle(root)
    assert receipt["presentation_order"] == "reverse"
    assert receipt["n_reports"] == 2


def test_standalone_bundle_rejects_legacy_schema_without_order_contract(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] = 1
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="schema_version mismatch"):
        exporter.verify_annotator_bundle(root)


@pytest.mark.parametrize("duplicate_key", ["blind_id", r"bl\u0069nd_id"])
def test_standalone_bundle_rejects_duplicate_packet_keys_even_if_rehashed(
    tmp_path, duplicate_key
):
    root = _write_bundle(tmp_path / "bundle", _rows())
    packet_path = root / "packet.jsonl"
    lines = packet_path.read_text(encoding="utf-8").splitlines()
    lines[0] = '{"' + duplicate_key + '":"H999",' + lines[0][1:]
    _rehash_packet(root, ("\n".join(lines) + "\n").encode("utf-8"))

    with pytest.raises(ValueError, match="duplicate JSON key.*blind_id.*packet line 1"):
        exporter.verify_annotator_bundle(root)


@pytest.mark.parametrize("duplicate_key", ["status", r"st\u0061tus"])
def test_standalone_bundle_rejects_duplicate_manifest_keys(
    tmp_path, duplicate_key
):
    root = _write_bundle(tmp_path / "bundle", _rows())
    manifest_path = root / "annotator_manifest.json"
    original = manifest_path.read_text(encoding="utf-8")
    manifest_path.write_text(
        '{"' + duplicate_key + '":"ambiguous",' + original[1:],
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate JSON key.*status.*annotator manifest"):
        exporter.verify_annotator_bundle(root)


def test_standalone_bundle_rejects_undeclared_manifest_fields(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["treatment_assignments"] = {"H001": "P6V"}
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="annotator manifest schema"):
        exporter.verify_annotator_bundle(root)


def test_standalone_bundle_rejects_modified_distribution_note(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["distribution_note"] = "H001 was produced by treatment P6V."
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="distribution_note"):
        exporter.verify_annotator_bundle(root)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("blind_id", 7),
        ("task_id", {"variant_id": "P6"}),
        ("question", {"variant_id": "D3"}),
        ("report_markdown", ["P6"]),
        ("question", ""),
        ("report_markdown", " "),
    ],
)
def test_standalone_bundle_rejects_nontext_or_empty_packet_fields(
    tmp_path, field, value
):
    rows = _rows()
    rows[0][field] = value
    root = _write_bundle(tmp_path / "bundle", rows)
    with pytest.raises(ValueError, match="packet.*(text|string)"):
        exporter.verify_annotator_bundle(root)


@pytest.mark.parametrize("n_reports", [0, 3, 2.0, True])
def test_standalone_bundle_rejects_incorrect_or_nonnumeric_report_count(
    tmp_path, n_reports
):
    root = _write_bundle(tmp_path / "bundle", _rows(), n_reports=n_reports)
    with pytest.raises(ValueError, match="n_reports"):
        exporter.verify_annotator_bundle(root)


def test_standalone_bundle_rejects_template_order_mismatch(tmp_path):
    rows = _rows()
    root = _write_bundle(
        tmp_path / "bundle", rows, template_ids=["H002", "H001"]
    )
    with pytest.raises(ValueError, match="order"):
        exporter.verify_annotator_bundle(root)


def test_window_custody_accepts_unchanged_synthetic_bundle(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    receipt = exporter.verify_annotator_bundle(root)
    assert receipt["status"] == "human_eval_annotator_distribution_verified"


def test_window_custody_rejects_same_byte_replacement_of_earlier_packet(
    tmp_path, monkeypatch
):
    root = _write_bundle(tmp_path / "bundle", _rows())
    target = root / "packet.jsonl"
    detached = tmp_path / "detached_packet.jsonl"
    original_reader = exporter._regular_bytes
    replaced = []

    def replace_after_packet_capture(path, *, label):
        content = original_reader(path, label=label)
        if label == "annotator ratings template" and not replaced:
            original = target.read_bytes()
            target.rename(detached)
            target.write_bytes(original)
            replaced.append(True)
        return content

    monkeypatch.setattr(exporter, "_regular_bytes", replace_after_packet_capture)
    with pytest.raises(ValueError, match="packet.jsonl changed during verification window|bundle root changed during verification window"):
        exporter.verify_annotator_bundle(root)
    assert replaced == [True]


def test_window_custody_rejects_late_in_place_instruction_change(
    tmp_path, monkeypatch
):
    root = _write_bundle(tmp_path / "bundle", _rows())
    original_reader = exporter._regular_bytes
    modified = []

    def alter_after_instruction_capture(path, *, label):
        content = original_reader(path, label=label)
        if label == "annotator instructions" and not modified:
            (root / "annotator_instructions.md").write_bytes(content + b"\nsynthetic change\n")
            modified.append(True)
        return content

    monkeypatch.setattr(exporter, "_regular_bytes", alter_after_instruction_capture)
    with pytest.raises(ValueError, match="annotator_instructions.md changed during verification window"):
        exporter.verify_annotator_bundle(root)
    assert modified == [True]


def test_window_custody_rejects_late_undeclared_artifact(tmp_path, monkeypatch):
    root = _write_bundle(tmp_path / "bundle", _rows())
    original_reader = exporter._regular_bytes
    introduced = []

    def introduce_after_instruction_capture(path, *, label):
        content = original_reader(path, label=label)
        if label == "annotator instructions" and not introduced:
            (root / "unexpected.txt").write_text("synthetic", encoding="utf-8")
            introduced.append(True)
        return content

    monkeypatch.setattr(exporter, "_regular_bytes", introduce_after_instruction_capture)
    with pytest.raises(ValueError, match="artifact set mismatch"):
        exporter.verify_annotator_bundle(root)
    assert introduced == [True]


def test_window_custody_rejects_same_byte_bundle_root_replacement(
    tmp_path, monkeypatch
):
    import shutil

    root = _write_bundle(tmp_path / "bundle", _rows())
    detached = tmp_path / "detached_bundle"
    original_reader = exporter._regular_bytes
    replaced = []

    def swap_root_after_instruction_capture(path, *, label):
        content = original_reader(path, label=label)
        if label == "annotator instructions" and not replaced:
            root.rename(detached)
            shutil.copytree(detached, root)
            replaced.append(True)
        return content

    monkeypatch.setattr(exporter, "_regular_bytes", swap_root_after_instruction_capture)
    with pytest.raises(ValueError, match="bundle root changed during verification window"):
        exporter.verify_annotator_bundle(root)
    assert replaced == [True]


def test_window_custody_rejects_late_template_mutation(tmp_path, monkeypatch):
    root = _write_bundle(tmp_path / "bundle", _rows())
    original_reader = exporter._regular_bytes
    modified = []

    def alter_after_manifest_capture(path, *, label):
        content = original_reader(path, label=label)
        if label == "annotator manifest" and not modified:
            (root / "ratings_template.csv").write_bytes(
                (root / "ratings_template.csv").read_bytes() + b"\n"
            )
            modified.append(True)
        return content

    monkeypatch.setattr(exporter, "_regular_bytes", alter_after_manifest_capture)
    with pytest.raises(ValueError, match="ratings_template.csv changed during verification window"):
        exporter.verify_annotator_bundle(root)
    assert modified == [True]



def test_independently_pinned_delivery_accepts_original_synthetic_bundle(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    pin = hashlib.sha256((root / "annotator_manifest.json").read_bytes()).hexdigest()
    receipt = exporter.verify_annotator_bundle(root, expected_manifest_sha256=pin)
    assert receipt["annotator_manifest_sha256"] == pin
    assert receipt["coordinator_artifacts_included"] is False


def test_independently_pinned_delivery_rejects_coherently_rehashed_report(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    original_pin = hashlib.sha256(
        (root / "annotator_manifest.json").read_bytes()
    ).hexdigest()
    modified = _rows()
    modified[0]["report_markdown"] += " Synthetic report substitution."
    packet = (chr(10).join(json.dumps(row, sort_keys=True) for row in modified) + chr(10)).encode()
    _rehash_packet(root, packet)
    # This local-only check cannot authenticate the original distribution.
    assert exporter.verify_annotator_bundle(root)["n_reports"] == 2
    with pytest.raises(ValueError, match="independently pinned"):
        exporter.verify_annotator_bundle(
            root, expected_manifest_sha256=original_pin
        )


def test_independently_pinned_delivery_rejects_wrong_valid_digest(tmp_path):
    root = _write_bundle(tmp_path / "bundle", _rows())
    with pytest.raises(ValueError, match="independently pinned"):
        exporter.verify_annotator_bundle(
            root, expected_manifest_sha256="0" * 64
        )


@pytest.mark.parametrize("invalid_pin", [
    "", "a" * 63, "A" * 64, "g" * 64, 123, b"a" * 64, True,
])
def test_independently_pinned_delivery_rejects_invalid_pins(tmp_path, invalid_pin):
    root = _write_bundle(tmp_path / "bundle", _rows())
    with pytest.raises(ValueError, match="64 lowercase hex digits"):
        exporter.verify_annotator_bundle(
            root, expected_manifest_sha256=invalid_pin
        )


def test_delivery_pin_cli_verify_only_passes(tmp_path, monkeypatch, capsys):
    import sys

    root = _write_bundle(tmp_path / "bundle", _rows())
    pin = hashlib.sha256((root / "annotator_manifest.json").read_bytes()).hexdigest()
    monkeypatch.setattr(sys, "argv", [
        "export_human_eval_annotator_bundle.py",
        "--output-root", str(root),
        "--verify-only", "--expected-manifest-sha256", pin,
    ])
    assert exporter.main() == 0
    assert "HUMAN EVAL ANNOTATOR EXPORT: PASS" in capsys.readouterr().out


def test_delivery_pin_cli_rejects_wrong_pin(tmp_path, monkeypatch):
    import sys

    root = _write_bundle(tmp_path / "bundle", _rows())
    monkeypatch.setattr(sys, "argv", [
        "export_human_eval_annotator_bundle.py",
        "--output-root", str(root),
        "--verify-only", "--expected-manifest-sha256", "0" * 64,
    ])
    with pytest.raises(SystemExit, match="independently pinned"):
        exporter.main()


def test_delivery_pin_cli_disallows_pin_during_unpinned_export(tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(sys, "argv", [
        "export_human_eval_annotator_bundle.py",
        "--output-root", str(tmp_path / "does-not-exist"),
        "--expected-manifest-sha256", "0" * 64,
    ])
    with pytest.raises(SystemExit, match="requires --verify-only"):
        exporter.main()



@pytest.mark.parametrize(
    ("mutate", "diagnostic"),
    [
        (lambda raw: raw.replace(b",H001,", b", H001,", 1), "already-trimmed"),
        (lambda raw: raw.replace(b",H001,", b",H001 ,", 1), "already-trimmed"),
        (lambda raw: raw.replace(b",H001,", b" ,H001,", 1), "must remain unscored"),
        (lambda raw: raw.replace(b",H001,", b',"H001"junk,', 1), "malformed CSV quoting"),
        (lambda raw: raw.replace(b",H001,", b',H001,"\r\n"', 1), "multiline CSV record"),
        (lambda raw: raw + b"\r\n", "blank physical CSV record"),
    ],
)
def test_standalone_bundle_rejects_rehashed_template_ambiguity(tmp_path, mutate, diagnostic):
    root = _write_bundle(tmp_path / "bundle", _rows())
    path = root / "ratings_template.csv"
    original = path.read_bytes()
    changed = mutate(original)
    assert changed != original
    path.write_bytes(changed)
    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"]["ratings_template"] = {
        "path": path.name, **exporter._fingerprint(changed),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match=diagnostic):
        exporter.verify_annotator_bundle(root)


@pytest.mark.parametrize(
    ("path", "substitute", "diagnostic"),
    [
        (("schema_version",), float, "schema_version mismatch"),
        (("coordinator_artifacts_included",), int, "coordinator_artifacts_included mismatch"),
        (("content_validator", "bytes"), float, "content validator source contract mismatch"),
        (("content_validator_runtime", "schema_version"), float, "content validator runtime contract mismatch"),
        (("content_validator_runtime", "schema_version"), bool, "content validator runtime contract mismatch"),
        (("content_validator_runtime", "markdown_options", "html"), int, "content validator runtime contract mismatch"),
        (("artifacts", "packet", "bytes"), float, "artifact fingerprint mismatch"),
        (("artifacts", "ratings_template", "bytes"), float, "artifact fingerprint mismatch"),
        (("artifacts", "annotator_instructions", "bytes"), float, "artifact fingerprint mismatch"),
    ],
)
def test_standalone_bundle_rejects_equal_value_wrong_manifest_numeric_type(
    tmp_path, path, substitute, diagnostic
):
    root = _write_bundle(tmp_path / "bundle", _rows())
    manifest_path = root / "annotator_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    parent = manifest
    for key in path[:-1]:
        parent = parent[key]
    value = parent[path[-1]]
    replacement = substitute(value)
    # Ordinary Python equality would accept these substitutions.
    assert replacement == value and type(replacement) is not type(value)
    parent[path[-1]] = replacement
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    modified_pin = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match=diagnostic):
        exporter.verify_annotator_bundle(
            root, expected_manifest_sha256=modified_pin
        )
