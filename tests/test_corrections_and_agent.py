import tempfile
import unittest
from pathlib import Path

from src.agent import ComplianceAgent, CorrectionWorkflowStatus, GeneratedNarrative
from src.corrections import CorrectionEngine, CorrectionSafetyError
from src.datasets.builder import to_bytes
from src.datasets.mutations import MUTATIONS, build_mutated
from src.validators import validate_invoice
from tests.helpers import VALIDATION_DATE, scenario_bytes, write_temp


def mutated(mutation_id: str) -> bytes:
    return to_bytes(build_mutated(next(m for m in MUTATIONS if m.mutation_id == mutation_id), 0))


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.engine = CorrectionEngine()

    def tearDown(self):
        self.tmp.cleanup()

    def _propose(self, payload: bytes):
        path = write_temp(payload, self.tmp.name)
        return path, self.engine.propose(path, validate_invoice(path, validation_date=VALIDATION_DATE))

    def test_derived_total_is_recalculated_on_a_copy(self):
        path, proposal = self._propose(mutated("wrong-bt112"))
        self.assertTrue(proposal.eligible)
        before = path.read_bytes()
        output = self.engine.apply(path, proposal, self.dir / "fixed.xml")
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(validate_invoice(output, validation_date=VALIDATION_DATE).selected_checks_pass)

    def test_primary_input_findings_are_never_auto_corrected(self):
        for mutation_id in ("rm-seller-vat", "future-date", "rm-buyer-name", "rate-with-percent"):
            with self.subTest(mutation_id):
                _, proposal = self._propose(mutated(mutation_id))
                self.assertFalse(proposal.eligible)
                self.assertEqual(proposal.patches, ())

    def test_safety_invariants(self):
        path, proposal = self._propose(mutated("wrong-bt115"))
        with self.assertRaises(CorrectionSafetyError):
            self.engine.apply(path, proposal, path)
        existing = self.dir / "exists.xml"
        existing.write_text("x")
        with self.assertRaises(CorrectionSafetyError):
            self.engine.apply(path, proposal, existing)
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaises(CorrectionSafetyError):
            self.engine.apply(path, proposal, self.dir / "new.xml")


class _BadProvider:
    def generate(self, payload):
        return tuple(GeneratedNarrative(r["rule_id"], "See https://evil.example", "x") for r in payload["rules"])


class _GoodProvider:
    def generate(self, payload):
        return tuple(GeneratedNarrative(r["rule_id"], "المبلغ المستحق غير مطابق", "الفرق في المجموع") for r in payload["rules"])


class AgentTests(unittest.TestCase):
    def test_trace_order_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_temp(mutated("wrong-bt115"), tmp)
            analysis = ComplianceAgent().analyze(path, validation_date=VALIDATION_DATE)
            tools = [event.tool_name for event in analysis.tool_trace]
            self.assertEqual(tools, ["validate_invoice", "retrieve_zatca_rule", "explain_issues", "propose_safe_correction"])
            issue = analysis.issues[0]
            self.assertEqual(issue.rule_id, "BR-CO-16")
            self.assertEqual(issue.sources[0].pages, "38")

    def test_clean_invoice_needs_no_tools_beyond_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = ComplianceAgent().analyze(write_temp(scenario_bytes(), tmp), validation_date=VALIDATION_DATE)
            self.assertTrue(analysis.selected_checks_pass)
            self.assertEqual([e.tool_name for e in analysis.tool_trace], ["validate_invoice"])

    def test_llm_output_with_url_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = ComplianceAgent(explanation_provider=_BadProvider()).analyze(write_temp(mutated("wrong-bt115"), tmp), validation_date=VALIDATION_DATE)
            self.assertEqual(analysis.explanation_mode, "fallback")

    def test_llm_rewrites_only_narrative(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = ComplianceAgent(explanation_provider=_GoodProvider()).analyze(write_temp(mutated("wrong-bt115"), tmp), validation_date=VALIDATION_DATE)
            self.assertEqual(analysis.explanation_mode, "llm")
            self.assertEqual(analysis.issues[0].rule_id, "BR-CO-16")
            self.assertTrue(analysis.issues[0].sources)

    def test_approval_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_temp(mutated("wrong-bt115"), tmp)
            agent = ComplianceAgent()
            waiting = agent.correct_and_revalidate(path, validation_date=VALIDATION_DATE, approved=False)
            self.assertIs(waiting.status, CorrectionWorkflowStatus.AWAITING_APPROVAL)
            done = agent.correct_and_revalidate(path, validation_date=VALIDATION_DATE, approved=True, output_path=Path(tmp) / "out.xml")
            self.assertIs(done.status, CorrectionWorkflowStatus.APPLIED_AND_REVALIDATED)
            self.assertEqual(done.comparison.resolved_rule_ids, ("BR-CO-16",))
            self.assertTrue(done.original_preserved)


if __name__ == "__main__":
    unittest.main()
