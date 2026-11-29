"""Synthetic-only tests for the joint automated-to-human distribution gate.

No genuine research artifacts, treatments, ratings, or participant data are
generated or modified. Two test tasks shorten the otherwise frozen 40-cell gate.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from scripts import build_human_eval_packet as builder
from scripts import export_human_eval_annotator_bundle as exporter
from scripts import verify_human_eval_automated_handoff as combined
from scripts import verify_human_eval_automated_run_lineage as lineage
from scripts import verify_human_eval_counterbalanced_handoff as handoff


TEST_TASKS = ("main-01", "main-02")


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _archive_input_manifest(root: Path) -> tuple[Path, str]:
    entries = []
    for name in (lineage.MAIN_REL, lineage.SUPPORT_REL):
        raw = (root / name).read_bytes()
        entries.append({
            "path": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        })
    entries.sort(key=lambda item: item["path"])
    canonical = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    manifest = {
        "schema_version": 1,
        "algorithm": "sha256",
        "artifacts": entries,
        "aggregate_sha256": hashlib.sha256(canonical).hexdigest(),
    }
    path = root / "frozen-input-manifest.json"
    path.write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path):
    task_path = tmp_path / "experiments/main_budget_tasks.json"
    task_path.parent.mkdir(parents=True)
    task_path.write_text(json.dumps({
        "task_set_id": "synthetic-main-test", "frozen_before_execution": True,
        "tasks": [{"id": task, "question": f"Fictitious question {task}?"}
                  for task in TEST_TASKS],
    }) + "\n", encoding="utf-8")
    main_rows, evaluator_rows = [], []
    for task in TEST_TASKS:
        for variant in lineage.VARIANTS:
            run = f"synthetic-{variant.lower()}-{task}"
            report = tmp_path / "outputs" / run / "research_report.md"
            report.parent.mkdir(parents=True)
            report.write_text("# Fictitious report\n\nNeutral synthetic content.\n")
            trace = tmp_path / "outputs/experiment_traces" / variant / f"{run}.json"
            trace.parent.mkdir(parents=True, exist_ok=True)
            trace.write_text(json.dumps({
                "schema_version": 2,
                "experiment": {
                    "variant_id": variant, "task_id": task,
                    "task_set_id": "synthetic-main-test",
                },
                "trace": {
                    "run_id": run, "variant_id": variant, "task_id": task,
                    "question": f"Fictitious question {task}?",
                    "completed": True,
                    "report_path": f"./outputs/{run}/research_report.pdf",
                },
            }))
            main_rows.append({
                "variant_id": variant, "task_id": task, "completed": "True",
                "successful_sources": "1", "total_tokens": "100",
                "model_calls": "1", "report_words": "10",
                "treatment_cost_usd": "0.01", "latency_seconds": "1.0",
                "posthoc_claims_checked": "2",
                "posthoc_strict_support_rate": "0.5",
                "posthoc_evaluator_cost_usd": "0.0125",
            })
            evaluator_rows.append({
                "variant_id": variant, "task_id": task, "run_id": run,
                "claims_checked": "2", "supported": "1",
                "partially_supported": "0", "unsupported": "1",
                "contradicted": "0",
                "strict_support_rate": "0.5",
                "estimated_cost_usd": "0.0125",
            })
    _write_csv(tmp_path / lineage.MAIN_REL, main_rows)
    _write_csv(tmp_path / lineage.SUPPORT_REL, evaluator_rows)
    packet_root = tmp_path / "outputs/human_eval"
    builder.build_packet(
        tmp_path / "outputs/experiment_traces", packet_root,
        task_manifest_path=task_path,
    )
    canonical_root = tmp_path / "canonical"
    reverse_root = tmp_path / "reverse"
    for output_root, order in ((canonical_root, "canonical"), (reverse_root, "reverse")):
        exporter.export_annotator_bundle(
            packet_root=packet_root, output_root=output_root,
            task_manifest_path=task_path, repo_root=tmp_path,
            presentation_order=order,
        )
    research_path, research_hash = _archive_input_manifest(tmp_path)
    return {
        "repo_root": tmp_path,
        "packet_root": packet_root,
        "canonical_root": canonical_root,
        "reverse_root": reverse_root,
        "research_manifest_path": research_path,
        "expected_research_manifest_sha256": research_hash,
        "expected_coordinator_manifest_sha256": hashlib.sha256(
            (packet_root / "manifest.json").read_bytes()
        ).hexdigest(),
        "task_manifest_path": task_path,
        "expected_tasks": TEST_TASKS,
    }


def test_composite_gate_proves_both_source_pins_and_report_run_coverage(case):
    receipt = combined.verify_automated_handoff(**case)
    assert receipt["status"] == "noncanonical_handoff_diagnostic_not_historical_release"
    assert receipt["historical_40_cell_source_checks_completed"] is False
    assert receipt["human_validation_performed"] is False
    assert receipt["n_reports"] == receipt["run_ids_matched"] == 8
    assert receipt["research_manifest_externally_pinned"] is True
    # This fixture has two synthetic tasks, not the published 40-cell archive.
    assert receipt["published_frozen_input_anchor_verified"] is False
    assert receipt["original_treatment_run_task_manifest_verified"] is False
    assert receipt["published_frozen_input_aggregate_sha256"] is None
    assert receipt["coordinator_manifest_externally_pinned"] is True
    assert receipt["presentation_orders"] == ["canonical", "reverse"]
    assert receipt["bundle_packet_sha256"]["canonical"] != receipt["bundle_packet_sha256"]["reverse"]
    for order, root_key in (("canonical", "canonical_root"), ("reverse", "reverse_root")):
        assert receipt["bundle_manifest_sha256"][order] == hashlib.sha256(
            (case[root_key] / "annotator_manifest.json").read_bytes()
        ).hexdigest()
    assert receipt["human_ratings_read"] is False
    assert all(secret not in json.dumps(receipt) for secret in (
        "blinding_key", '"run_id":', '"variant_id":', "synthetic-d3", "annotator_id",
    ))



@pytest.mark.parametrize("field, value, expected", [
    ("posthoc_strict_support_rate", "0.75", "strict support rate mirror mismatch"),
    ("posthoc_evaluator_cost_usd", "0.05", "evaluator cost mirror mismatch"),
])
def test_handoff_rejects_rehashed_mismatched_automated_measurements(
    case, field, value, expected,
):
    """Matching run IDs and freshly hashed CSVs must not conceal score/cost drift."""
    path = case["repo_root"] / lineage.MAIN_REL
    rows = lineage._read_study_csv(path.read_bytes(), path=path)
    rows[0][field] = value
    _write_csv(path, rows)
    research_path, research_hash = _archive_input_manifest(case["repo_root"])
    case["research_manifest_path"] = research_path
    case["expected_research_manifest_sha256"] = research_hash

    with pytest.raises(ValueError, match=expected):
        combined.verify_automated_handoff(**case)


def test_distribution_alone_can_pass_when_evaluator_run_was_replaced(case):
    path = case["repo_root"] / lineage.SUPPORT_REL
    rows = lineage._read_study_csv(path.read_bytes(), path=path)
    rows[0]["run_id"] = "synthetic-replacement-run"
    _write_csv(path, rows)
    research_path, research_hash = _archive_input_manifest(case["repo_root"])
    case["research_manifest_path"] = research_path
    case["expected_research_manifest_sha256"] = research_hash

    assert handoff.verify_counterbalanced_handoff(
        packet_root=case["packet_root"],
        canonical_root=case["canonical_root"],
        reverse_root=case["reverse_root"],
        expected_coordinator_manifest_sha256=case["expected_coordinator_manifest_sha256"],
        expected_n_reports=8,
        task_manifest_path=case["task_manifest_path"],
        repo_root=case["repo_root"],
    )["n_reports"] == 8
    with pytest.raises(ValueError, match="run lineage mismatch"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize("pin", ["research", "coordinator"])
def test_rejects_rewritten_or_wrong_external_anchors(case, pin):
    field = ("expected_research_manifest_sha256" if pin == "research"
             else "expected_coordinator_manifest_sha256")
    case[field] = "0" * 64
    with pytest.raises(ValueError, match="independently retained pin"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize("pin", ["research", "coordinator"])
def test_rejects_missing_or_invalid_pin_before_examining_sources(case, pin):
    field = ("expected_research_manifest_sha256" if pin == "research"
             else "expected_coordinator_manifest_sha256")
    case[field] = None
    with pytest.raises(ValueError, match="64 lowercase hexadecimal"):
        combined.verify_automated_handoff(**case)


def test_does_not_accept_two_bundles_with_same_order(case):
    case["canonical_root"], case["reverse_root"] = (
        case["reverse_root"], case["canonical_root"]
    )
    with pytest.raises(ValueError, match="expected presentation order"):
        combined.verify_automated_handoff(**case)


def test_source_drift_between_both_successful_checks_fails_closed(case, monkeypatch):
    actual_handoff = handoff.verify_counterbalanced_handoff

    def changed_after_handoff(**kwargs):
        receipt = actual_handoff(**kwargs)
        with (case["repo_root"] / lineage.SUPPORT_REL).open("ab") as stream:
            stream.write(b"\n")
        return receipt

    monkeypatch.setattr(handoff, "verify_counterbalanced_handoff", changed_after_handoff)
    with pytest.raises(ValueError, match="common-evaluator CSV changed during combined"):
        combined.verify_automated_handoff(**case)


def test_does_not_write_to_any_frozen_or_distribution_inputs(case):
    files = (
        case["packet_root"] / "manifest.json",
        case["packet_root"] / "blinding_key.csv",
        case["repo_root"] / lineage.MAIN_REL,
        case["repo_root"] / lineage.SUPPORT_REL,
        case["canonical_root"] / "packet.jsonl",
        case["reverse_root"] / "packet.jsonl",
        case["research_manifest_path"],
    )
    before = {path: path.read_bytes() for path in files}
    combined.verify_automated_handoff(**case)
    assert before == {path: path.read_bytes() for path in files}

@pytest.mark.parametrize(("label", "root_key", "filename"), [
    ("coordinator packet.jsonl", "packet_root", "packet.jsonl"),
    ("coordinator ratings_template.csv", "packet_root", "ratings_template.csv"),
    ("canonical packet.jsonl", "canonical_root", "packet.jsonl"),
    ("reverse ratings_template.csv", "reverse_root", "ratings_template.csv"),
    ("frozen task manifest", "task_manifest_path", None),
    ("frozen annotator guide", "annotator_guide_path", None),
])
def test_rejects_shared_source_or_distribution_drift_after_verifiers(
    case, monkeypatch, label, root_key, filename,
):
    """Both component verifiers can pass before a distributed input changes."""
    if root_key == "annotator_guide_path":
        guide = case["repo_root"] / "synthetic-frozen-guide.md"
        guide.write_bytes(exporter.DEFAULT_ANNOTATOR_GUIDE.read_bytes())
        case["annotator_guide_path"] = guide

    target = case[root_key]
    if filename is not None:
        target = target / filename
    actual_handoff = handoff.verify_counterbalanced_handoff

    def changed_after_both_checks(**kwargs):
        receipt = actual_handoff(**kwargs)
        with target.open("ab") as stream:
            stream.write(b"\n")
        return receipt

    monkeypatch.setattr(
        handoff, "verify_counterbalanced_handoff", changed_after_both_checks
    )
    with pytest.raises(ValueError, match=label + " changed during combined"):
        combined.verify_automated_handoff(**case)


def test_detects_first_bundle_mutation_between_counterbalanced_checks(
    case, monkeypatch,
):
    """A validated canonical bundle must remain stable during reverse audit."""
    actual = exporter.verify_annotator_bundle_against_source

    def changed_after_canonical(**kwargs):
        receipt = actual(**kwargs)
        if kwargs["expected_presentation_order"] == "canonical":
            with (case["canonical_root"] / "packet.jsonl").open("ab") as stream:
                stream.write(b"\n")
        return receipt

    monkeypatch.setattr(
        exporter, "verify_annotator_bundle_against_source", changed_after_canonical
    )
    with pytest.raises(ValueError, match="canonical packet.jsonl changed during combined"):
        combined.verify_automated_handoff(**case)



def test_default_frozen_task_gate_rejects_newly_pinned_nonpublished_input_matrix(case):
    # A locally rehashed, pinned synthetic input manifest is not sufficient
    # to assert continuity with the historical published 40-cell experiment.
    case["expected_tasks"] = lineage.TASKS
    with pytest.raises(ValueError, match="published frozen input aggregate SHA-256 mismatch"):
        combined.verify_automated_handoff(**case)


def test_canonical_handoff_rejects_task_manifest_not_used_by_original_run(
    case, monkeypatch,
):
    """Synthetic fixture: isolate task source pin; no archival PASS is claimed."""
    monkeypatch.setattr(
        combined.published, "verify_published_frozen_inputs", lambda **_kwargs: {}
    )
    case["expected_tasks"] = lineage.TASKS
    with pytest.raises(
        ValueError, match="task manifest differs from the original treatment-run source"
    ):
        combined.verify_automated_handoff(**case)


def test_canonical_handoff_checks_original_task_source_before_packet(
    case, monkeypatch,
):
    """Fail closed before either packet check if task attestation fails."""
    seen = []
    monkeypatch.setattr(
        combined.published, "verify_published_frozen_inputs",
        lambda **_kwargs: seen.append("published"),
    )

    def reject_tasks(**_kwargs):
        seen.append("original_tasks")
        raise ValueError("synthetic original-task-source sentinel")

    monkeypatch.setattr(
        combined.frozen_tasks, "verify_frozen_task_manifest", reject_tasks
    )
    monkeypatch.setattr(
        combined.lineage, "audit_files",
        lambda **_kwargs: pytest.fail("lineage checked before source attestation"),
    )
    monkeypatch.setattr(
        combined.handoff, "verify_counterbalanced_handoff",
        lambda **_kwargs: pytest.fail("distribution checked before source attestation"),
    )
    case["expected_tasks"] = lineage.TASKS
    with pytest.raises(ValueError, match="synthetic original-task-source sentinel"):
        combined.verify_automated_handoff(**case)
    assert seen == ["published", "original_tasks"]


def test_canonical_receipt_records_both_independent_source_checks(
    case, monkeypatch,
):
    """Stubbed components exercise control flow; evidence is wholly synthetic."""
    checked = []
    monkeypatch.setattr(
        combined.published, "verify_published_frozen_inputs",
        lambda **_kwargs: checked.append("published"),
    )

    def attest_source(**kwargs):
        assert kwargs["task_manifest_path"] == case["task_manifest_path"]
        checked.append("original_tasks")

    monkeypatch.setattr(
        combined.frozen_tasks, "verify_frozen_task_manifest", attest_source
    )
    monkeypatch.setattr(
        combined.lineage, "audit_files",
        lambda **_kwargs: {
            "schema_version": 1, "study_id": "budget-main-v1",
            "status": "human_packet_automated_run_lineage_consistent",
            "n_tasks": 10, "n_reports": 40, "run_ids_matched": 40,
            "archival_manifest_externally_pinned": True,
            "human_ratings_read": False, "treatment_outputs_rerun": False,
            "evaluator_outputs_rerun": False,
        },
    )
    monkeypatch.setattr(
        combined.handoff, "verify_counterbalanced_handoff",
        lambda **_kwargs: {
            "schema_version": 1, "study_id": "budget-main-v1",
            "status": "human_eval_counterbalanced_handoff_verified",
            "n_reports": 40,
            "coordinator_manifest_sha256": case["expected_coordinator_manifest_sha256"],
            "presentation_orders": ["canonical", "reverse"],
            "bundles": {
                order: {
                    field: hashlib.sha256(
                        (case[root_key] / filename).read_bytes()
                    ).hexdigest()
                    for field, filename in (
                        ("packet_sha256", "packet.jsonl"),
                        ("ratings_template_sha256", "ratings_template.csv"),
                        ("annotator_guide_sha256", "annotator_instructions.md"),
                        ("annotator_manifest_sha256", "annotator_manifest.json"),
                    )
                }
                for order, root_key in (
                    ("canonical", "canonical_root"), ("reverse", "reverse_root")
                )
            },
        },
    )
    case["expected_tasks"] = lineage.TASKS
    result = combined.verify_automated_handoff(**case)
    assert checked == ["published", "original_tasks"]
    assert result["published_frozen_input_anchor_verified"] is True
    assert result["original_treatment_run_task_manifest_verified"] is True
    assert result["n_reports"] == result["run_ids_matched"] == 40
    assert result["status"] == "automated_run_and_counterbalanced_handoff_verified"
    assert result["historical_40_cell_source_checks_completed"] is True
    assert result["human_validation_performed"] is False


@pytest.mark.parametrize(("component", "field", "replacement", "message"), [
    ("lineage", "n_reports", 7, "automated packet reports"),
    ("lineage", "run_ids_matched", 7, "automated evaluator run IDs"),
    ("distribution", "n_reports", 7, "counterbalanced distribution reports"),
    ("lineage", "n_reports", True, "automated packet reports"),
    ("lineage", "status", "diagnostic_only", "lineage component did not verify"),
    ("distribution", "status", "diagnostic_only", "distribution component did not verify"),
])
def test_joint_handoff_rejects_incomplete_or_nonverifying_component_receipts(
    case, monkeypatch, component, field, replacement, message,
):
    """Even a pinned, intact packet must not inherit an invalid component PASS."""
    module, attribute = (
        (combined.lineage, "audit_files") if component == "lineage"
        else (combined.handoff, "verify_counterbalanced_handoff")
    )
    original = getattr(module, attribute)

    def altered(**kwargs):
        receipt = original(**kwargs)
        return {**receipt, field: replacement}

    monkeypatch.setattr(module, attribute, altered)
    with pytest.raises(ValueError, match=message):
        combined.verify_automated_handoff(**case)


def test_joint_handoff_rejects_matching_but_incomplete_component_counts(
    case, monkeypatch,
):
    """Two agreeing short receipts are not a valid eight-cell synthetic matrix."""
    original_lineage = combined.lineage.audit_files
    original_distribution = combined.handoff.verify_counterbalanced_handoff

    def short_lineage(**kwargs):
        receipt = original_lineage(**kwargs)
        return {**receipt, "n_reports": 7, "run_ids_matched": 7}

    def short_distribution(**kwargs):
        receipt = original_distribution(**kwargs)
        return {**receipt, "n_reports": 7}

    monkeypatch.setattr(combined.lineage, "audit_files", short_lineage)
    monkeypatch.setattr(
        combined.handoff, "verify_counterbalanced_handoff", short_distribution
    )
    with pytest.raises(ValueError, match="expected 8 reports"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize(("component", "field", "replacement", "message"), [
    ("lineage", "schema_version", 2, "automated lineage component receipt identity"),
    ("distribution", "study_id", "other-study", "distribution component receipt identity"),
    ("lineage", "n_tasks", 1, "automated lineage task count"),
    ("lineage", "human_ratings_read", True, "human_ratings_read receipt contract"),
    ("lineage", "treatment_outputs_rerun", True, "treatment_outputs_rerun receipt contract"),
    ("lineage", "evaluator_outputs_rerun", True, "evaluator_outputs_rerun receipt contract"),
    ("distribution", "coordinator_manifest_sha256", "0" * 64, "pinned coordinator manifest"),
    ("distribution", "presentation_orders", ["reverse", "canonical"], "presentation-order contract"),
])
def test_composite_rejects_inconsistent_component_identity_or_attestation(
    case, monkeypatch, component, field, replacement, message,
):
    """A component's status must not promote a contradictory identity or claim."""
    module, attribute = (
        (combined.lineage, "audit_files") if component == "lineage"
        else (combined.handoff, "verify_counterbalanced_handoff")
    )
    actual = getattr(module, attribute)

    def altered(**kwargs):
        receipt = actual(**kwargs)
        return {**receipt, field: replacement}

    monkeypatch.setattr(module, attribute, altered)
    with pytest.raises(ValueError, match=message):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize(("order", "field"), [
    (order, field)
    for order in ("canonical", "reverse")
    for field in (
        "packet_sha256", "ratings_template_sha256", "annotator_guide_sha256",
        "annotator_manifest_sha256",
    )
])
def test_composite_rejects_bundle_digest_claim_not_matching_captured_bytes(
    case, monkeypatch, order, field,
):
    """A plausible component PASS cannot certify invented delivery digests."""
    actual = combined.handoff.verify_counterbalanced_handoff

    def altered(**kwargs):
        receipt = actual(**kwargs)
        return {
            **receipt,
            "bundles": {
                **receipt["bundles"],
                order: {**receipt["bundles"][order], field: "0" * 64},
            },
        }

    monkeypatch.setattr(combined.handoff, "verify_counterbalanced_handoff", altered)
    with pytest.raises(ValueError, match=f"{order} distribution {field}"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize("bad_bundles", [
    {},
    {"canonical": None, "reverse": None},
    {"canonical": {}, "reverse": {}, "extra": {}},
])
def test_composite_rejects_malformed_distribution_bundle_receipt(
    case, monkeypatch, bad_bundles,
):
    actual = combined.handoff.verify_counterbalanced_handoff

    def altered(**kwargs):
        receipt = actual(**kwargs)
        return {**receipt, "bundles": bad_bundles}

    monkeypatch.setattr(combined.handoff, "verify_counterbalanced_handoff", altered)
    with pytest.raises(ValueError, match="distribution component bundle"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize("order", ["canonical", "reverse"])
def test_joint_handoff_rejects_secret_injected_after_distribution_component(
    case, monkeypatch, order,
):
    """Final digest checks alone miss a newly added coordinator-only file."""
    actual = combined.handoff.verify_counterbalanced_handoff

    def injected_after_pair(**kwargs):
        receipt = actual(**kwargs)
        (case[f"{order}_root"] / "blinding_key.csv").write_text(
            "coordinator-only secret -- synthetic sentinel", encoding="utf-8"
        )
        return receipt

    monkeypatch.setattr(combined.handoff, "verify_counterbalanced_handoff", injected_after_pair)
    with pytest.raises(ValueError, match="annotator bundle artifact set mismatch"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize("order", ["canonical", "reverse"])
def test_joint_handoff_rejects_identical_byte_inode_replacement_after_component(
    case, monkeypatch, order,
):
    """A replaced distribution file is not the one checked by the component."""
    actual = combined.handoff.verify_counterbalanced_handoff

    def swapped_after_pair(**kwargs):
        receipt = actual(**kwargs)
        guide = case[f"{order}_root"] / "annotator_instructions.md"
        original = guide.read_bytes()
        guide.unlink()
        guide.write_bytes(original)
        return receipt

    monkeypatch.setattr(combined.handoff, "verify_counterbalanced_handoff", swapped_after_pair)
    with pytest.raises(ValueError, match=f"{order} distribution inventory or file identity changed"):
        combined.verify_automated_handoff(**case)


@pytest.mark.parametrize("source", [
    "coordinator_blinding_key",
    "coordinator_manifest",
    "research_manifest",
    "frozen_tasks",
    "treatment_csv",
    "evaluator_csv",
])
def test_joint_handoff_rejects_same_byte_replacement_of_nondistribution_source(
    case, monkeypatch, source,
):
    """SHA-256 still matches, but the original handoff source inode was swapped."""
    targets = {
        "coordinator_blinding_key": case["packet_root"] / "blinding_key.csv",
        "coordinator_manifest": case["packet_root"] / "manifest.json",
        "research_manifest": case["research_manifest_path"],
        "frozen_tasks": case["task_manifest_path"],
        "treatment_csv": case["repo_root"] / lineage.MAIN_REL,
        "evaluator_csv": case["repo_root"] / lineage.SUPPORT_REL,
    }
    target = targets[source]
    actual = combined.handoff.verify_counterbalanced_handoff

    def replaced_after_component(**kwargs):
        receipt = actual(**kwargs)
        retained = target.read_bytes()
        replacement = target.with_name(target.name + ".synthetic-replacement")
        replacement.write_bytes(retained)
        replacement.replace(target)
        assert target.read_bytes() == retained
        return receipt

    monkeypatch.setattr(
        combined.handoff, "verify_counterbalanced_handoff",
        replaced_after_component,
    )
    with pytest.raises(ValueError, match="file identity changed during combined handoff"):
        combined.verify_automated_handoff(**case)
