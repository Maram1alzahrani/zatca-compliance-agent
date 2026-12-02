import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

from src.validators import implemented_rule_ids
from src.validators.catalog import OFFICIAL_DIR, code_lists, data_dictionary, documents, official_rules, verify_source_files
from src.validators.coverage import NOT_IMPLEMENTED

ROOT = Path(__file__).resolve().parents[1]


class CatalogTests(unittest.TestCase):
    def test_official_files_match_manifest_checksums(self):
        self.assertEqual(verify_source_files(), {"SRC-XML-1.2": True, "SRC-DD-2023-05-19": True, "SRC-SEC-1.2": True})

    def test_sources_are_zatca_hosted(self):
        for item in documents().values():
            self.assertTrue(item["url"].startswith("https://zatca.gov.sa/"), item["url"])

    def test_every_section_13_rule_is_accounted_for(self):
        from src.validators.catalog import all_rules

        self.assertEqual(len(official_rules()), 181)
        rules = set(all_rules())
        implemented = set(implemented_rule_ids())
        self.assertEqual(rules, implemented | set(NOT_IMPLEMENTED))
        self.assertFalse(implemented & set(NOT_IMPLEMENTED))
        self.assertEqual(len(implemented & set(official_rules())), 180)
        self.assertEqual(len(implemented), 189)

    def test_known_rule_pages_match_the_pdf(self):
        rules = official_rules()
        # Page numbers checked by hand against the printed footer "Version 1.2 N / 72".
        expected = {"BR-02": 35, "BR-CO-16": 38, "BR-S-09": 39, "BR-KSA-08": 48, "BR-KSA-40": 56, "BR-KSA-EN16931-11": 67, "BR-KSA-F-06": 69}
        for rule_id, page in expected.items():
            self.assertEqual(rules[rule_id]["pdf_page"], page, rule_id)

    def test_messages_are_clean_text(self):
        for rule in official_rules().values():
            self.assertTrue(rule["message"])
            self.assertNotIn("ubl:Invoice /", rule["message"], rule["rule_id"])

    def test_data_dictionary_has_status_for_each_document_type(self):
        terms = data_dictionary()
        self.assertGreaterEqual(len(terms), 150)
        bt1 = next(t for t in terms if t["term_id"] == "BT-1")
        self.assertEqual(bt1["max_chars"], 127)
        bt25 = next(t for t in terms if t["term_id"] == "BT-25")
        self.assertEqual(bt25["ksa_status"]["tax_invoice"], "NA")
        self.assertEqual(bt25["ksa_status"]["tax_credit_note"], "M")

    def test_code_lists_cite_pages(self):
        for name, value in code_lists().items():
            source = value["source"]
            self.assertTrue("pdf_page" in source or source.get("source_id") == "SRC-SDK-SCHEMATRON", name)
        self.assertIn("VATEX-SA-EDU", code_lists()["vat_exemption_reason_codes"]["by_category"]["Z"])

    def test_sdk_rules_are_recorded_with_checksums(self):
        from src.validators.catalog import sdk_rules, sdk_severity

        sdk = sdk_rules()
        self.assertTrue(sdk["schematrons"])
        self.assertEqual(sdk_severity("BR-KSA-09"), "warning")
        self.assertEqual(sdk_severity("BR-KSA-40"), "error")
        self.assertIsNone(sdk_severity("BR-KSA-80"))  # newer than this SDK

    @unittest.skipUnless(importlib.util.find_spec("pypdf") and importlib.util.find_spec("openpyxl"), "build extras not installed")
    def test_committed_catalog_matches_a_rebuild(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_official_catalog.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
