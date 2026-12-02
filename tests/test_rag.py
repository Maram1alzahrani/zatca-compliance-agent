import tempfile
import unittest
from pathlib import Path

from src.rag import RetrievalError, VerifiedRuleRetriever, build_corpus, build_grounding_context, trusted_zatca_url


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.retriever = VerifiedRuleRetriever()

    def test_corpus_covers_catalog_and_xsd(self):
        self.assertEqual(len(build_corpus()), 192)

    def test_exact_lookup_returns_page_and_terms(self):
        hit = self.retriever.retrieve_rule("br-ksa-40").hits[0].evidence
        self.assertEqual(hit.sources[0].pages, "56")
        self.assertIn("BT-31", hit.official_identifiers)
        self.assertEqual(hit.implementation, "IMPLEMENTED_FULL")

    def test_unimplemented_rule_reports_reason(self):
        hit = self.retriever.retrieve_rule("BR-KSA-CL-06").hits[0].evidence
        self.assertEqual(hit.implementation, "NOT_IMPLEMENTED_PENDING_CODE_LIST")
        self.assertEqual(self.retriever.retrieve_rule("BR-KSA-40").hits[0].evidence.official_severity, "error")

    def test_english_and_arabic_search(self):
        self.assertEqual(self.retriever.search("seller VAT number 15 digits").hits[0].evidence.rule_id, "BR-KSA-40")
        arabic = [h.evidence.rule_id for h in self.retriever.search("تاريخ التوريد", 3).hits]
        self.assertIn("BR-KSA-15", arabic)

    def test_unknown_rule_and_empty_query(self):
        self.assertEqual(self.retriever.retrieve_rule("BR-NOPE").hits, ())
        with self.assertRaises(RetrievalError):
            self.retriever.search("  ")

    def test_glossary_must_be_marked_internal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "g.yaml"
            path.write_text("authority: OFFICIAL\nterms: {}\n", encoding="utf-8")
            with self.assertRaises(RetrievalError):
                VerifiedRuleRetriever(path)

    def test_url_trust(self):
        self.assertTrue(trusted_zatca_url("https://zatca.gov.sa/x.pdf"))
        self.assertFalse(trusted_zatca_url("http://zatca.gov.sa/x.pdf"))
        self.assertFalse(trusted_zatca_url("https://zatca.gov.sa.evil.com/x"))

    def test_grounding_context(self):
        context = build_grounding_context(self.retriever.retrieve_rule("BR-CO-15"))
        self.assertEqual(context["grounding_status"], "OFFICIAL_EVIDENCE_AVAILABLE")
        self.assertTrue(context["generation_policy"]["must_not_claim_full_or_official_compliance"])


if __name__ == "__main__":
    unittest.main()
