"""Regression checks for README research-claim status. No treatments or evaluations."""
from pathlib import Path
import unittest

README = Path(__file__).resolve().parents[1] / "README.md"


def section(doc, start, end):
    return doc.split(start + "\n", 1)[1].split(end + "\n", 1)[0]


class ReadmeResearchClaimsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = README.read_text(encoding="utf-8")

    def test_retained_outputs_do_not_assert_original_source_authenticity(self):
        status = section(self.doc, "## Research status", "## Experimental design")
        self.assertIn("original reports/traces **not independently authenticated**", status)
        self.assertIn("Pending original-source authentication", status)
        self.assertIn("an access and custody gap", status)
        self.assertIn("Authenticated blinded distribution", status)
        self.assertNotIn("provenance-verified, and preserved", status)

    def test_fixed_order_is_not_randomized_causal_evidence(self):
        design = section(self.doc, "## Experimental design", "## Research pipeline")
        outcomes = section(self.doc, "## What is measured", "## Human evaluation")
        self.assertIn("do not isolate causal effects", design)
        self.assertIn("exact sign-flip p-values", outcomes)
        self.assertIn("not design-based randomization-test evidence", outcomes)
        self.assertIn("sign exchangeability has not been established", outcomes)
        self.assertNotIn("sign-flip/randomization p-values", outcomes)

    def test_historical_measurement_comparability_is_not_overclaimed(self):
        pipeline = section(self.doc, "## Research pipeline", "## What is measured")
        outcomes = section(self.doc, "## What is measured", "## Human evaluation")
        self.assertIn("three evaluator-only recovered cells, all in P6V", pipeline)
        self.assertIn("main-02, main-08, main-10", pipeline)
        self.assertIn("changed the empty-evidence input policy", pipeline)
        self.assertIn("`zero_successful_sources` for P6V/main-10", pipeline)
        self.assertIn("37 legacy status fields are unspecified", pipeline)
        self.assertIn("do **not** establish identical evaluator policy", pipeline)
        self.assertIn("direction or magnitude of bias", pipeline)
        self.assertIn("docs/HISTORICAL_EVALUATOR_MEASUREMENT_PARTITION.md", pipeline)
        self.assertIn("Do not exclude, replace or re-score", pipeline)
        self.assertNotIn("same common post-hoc evaluator", pipeline)
        self.assertIn("not independently established factual accuracy", outcomes)
        self.assertIn("would not by themselves establish claim-level classification accuracy", outcomes)
        self.assertIn("docs/HISTORICAL_COMMON_EVALUATOR_SOURCE_POLICY.md", outcomes)

    def test_nonsignificance_does_not_establish_equivalence(self):
        outcomes = section(self.doc, "## What is measured", "## Human evaluation")
        frozen = (README.parent / "paper" / "MAIN_STUDY_INFERENCE.md").read_text(encoding="utf-8")
        verification = frozen.split("### P6V_minus_P6_verification", 1)[1].split("## Cost-quality Pareto view", 1)[0]
        self.assertEqual(frozen.count("Holm-adjusted p across the three primary contrasts: 1.0000"), 3)
        self.assertIn("Paired-bootstrap 95% CI: [-0.2958, 0.0792]", verification)
        self.assertIn("paired-bootstrap 95% intervals that each span zero", outcomes)
        self.assertIn("Nonsignificance is not evidence of equivalence or noninferiority", outcomes)
        self.assertIn("[-0.2958, 0.0792]", outcomes)
        self.assertIn("No equivalence or noninferiority margin or test was specified", outcomes)
        self.assertIn("not human-quality results", outcomes)

    def test_postcollection_freeze_and_required_covers_are_discoverable(self):
        status = section(self.doc, "## Research status", "## Experimental design")
        map_text = section(self.doc, "## Reproducibility map", "## Core agent capabilities")
        rules = section(self.doc, "## Research integrity rules", "## Limitations and threats to validity")
        self.assertIn("paper/MAIN_STUDY_REPORTING_COVER.md", status)
        self.assertIn("docs/MAIN_STUDY_QUALIFIED_REPORTING.md", status)
        self.assertIn("committed after treatment and evaluator recovery", map_text)
        self.assertIn("reporting requires the qualification cover", map_text)
        self.assertNotIn("Frozen confirmatory main-study inference", map_text)
        self.assertIn("Prospective precollection statistical preregistration", rules)
        self.assertIn("not established", rules)

    def test_human_eval_entrypoint_does_not_bypass_source_and_release_gates(self):
        human = section(self.doc, "## Human evaluation", "## Reproducibility map")
        pipeline = section(self.doc, "## Research pipeline", "## What is measured")
        self.assertIn("Genuine-study preparation and distribution are blocked", human)
        self.assertIn("docs/HUMAN_EVAL_ARCHIVE_RECOVERY.md", human)
        self.assertIn("docs/HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md#procedure", human)
        self.assertIn("no prior packet or ratings existed", human)
        self.assertIn("stop and investigate", human)
        self.assertIn("paper/HUMAN_EVAL_ASSIGNMENT_PLAN.md", human)
        self.assertIn("#joint-verification-before-release", human)
        self.assertIn("approved order-specific digest", human)
        self.assertIn("not authorization to distribute", human)
        self.assertNotIn("python scripts/build_human_eval_packet.py", human)
        self.assertNotIn("python -m scripts.build_human_eval_packet", human)
        self.assertIn("TRACE --> AUTH", pipeline)
        self.assertIn("AUTH --> BLIND", pipeline)
        self.assertIn("BLIND --> HANDOFF", pipeline)
        self.assertIn("HANDOFF --> HUMAN", pipeline)
        self.assertNotIn("TRACE --> BLIND", pipeline)
        self.assertNotIn("BLIND --> HUMAN", pipeline)

    def test_genuine_handoff_gate_is_not_optional_for_release(self):
        gate = (README.parent / "docs" / "HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md").read_text(encoding="utf-8")
        status = gate.split("## Why the joint check is needed", 1)[0]
        self.assertIn("Required operational pre-distribution check", status)
        self.assertIn("Optional for synthetic/offline diagnostics", status)
        self.assertIn("diagnostic PASS cannot authorize", status)
        self.assertIn("necessary but not sufficient", status)

    def test_scientific_claim_stages_are_kept_distinct(self):
        status = section(self.doc, "## Research status", "## Experimental design")
        self.assertIn("The five-task pilot is diagnostic", status)
        self.assertIn("later sensitivity analyses are exploratory", status)
        self.assertIn("human validation is pending", status)


if __name__ == "__main__":
    unittest.main()
