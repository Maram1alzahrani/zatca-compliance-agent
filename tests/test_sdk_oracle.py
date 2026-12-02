import unittest
from pathlib import Path

from evaluation.sdk_oracle import build_sdk_command, parse_sdk_global_result, parse_sdk_rule_ids


class SdkOracleTests(unittest.TestCase):
    def test_parse_global_result(self):
        self.assertEqual(parse_sdk_global_result("...\nGLOBAL VALIDATION RESULT - PASSED\n"), "PASSED")
        with self.assertRaises(ValueError):
            parse_sdk_global_result("no result")
        with self.assertRaises(ValueError):
            parse_sdk_global_result("GLOBAL VALIDATION RESULT - PASSED GLOBAL VALIDATION RESULT - FAILED")

    def test_parse_rule_ids(self):
        output = "[ERROR] code=BR-KSA-37 ...\n[WARN] BR-KSA-EN16931-11 mismatch; BR-CO-15"
        self.assertEqual(parse_sdk_rule_ids(output), ("BR-CO-15", "BR-KSA-37", "BR-KSA-EN16931-11"))

    def test_command_template_needs_one_placeholder(self):
        argv = build_sdk_command("fatoora -validate -invoice {invoice}", Path("a b.xml"))
        self.assertEqual(argv[:3], ("fatoora", "-validate", "-invoice"))
        self.assertTrue(argv[3].endswith("a b.xml"))
        with self.assertRaises(ValueError):
            build_sdk_command("fatoora", Path("a.xml"))


if __name__ == "__main__":
    unittest.main()
