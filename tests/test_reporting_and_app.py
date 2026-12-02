import json
import unittest
from pathlib import Path

from app.service import DemoService, UploadValidationError, validate_upload
from src.datasets.builder import to_bytes
from src.datasets.mutations import MUTATIONS, build_mutated
from tests.helpers import VALIDATION_DATE, scenario_bytes

ROOT = Path(__file__).resolve().parents[1]


class ServiceTests(unittest.TestCase):
    def test_upload_validation(self):
        for name, payload in (("a.txt", b"<a/>"), ("a.xml", b""), ("a.xml", b"plain")):
            with self.assertRaises(UploadValidationError):
                validate_upload(name, payload)

    def test_report_contains_profile_pages_and_unexecuted_rules(self):
        payload = to_bytes(build_mutated(next(m for m in MUTATIONS if m.mutation_id == "rm-seller-district"), 0))
        result = DemoService().analyze(display_filename="../../etc/x.xml", payload=payload, validation_date=VALIDATION_DATE)
        report = result.report
        self.assertEqual(report["invoice"]["display_filename"], "x.xml")
        self.assertFalse(report["selected_checks_pass"])
        self.assertEqual(report["document_profile"]["type_code"], "388")
        self.assertEqual({r["rule_id"] for r in report["rules_not_executed"]}, {"BR-KSA-CL-06", "SFIS-STAMP-CHAIN"})
        issue = next(i for i in report["detected_issues"] if i["rule_id"] == "BR-KSA-09")
        self.assertEqual(issue["sources"][0]["pages"], "49")
        self.assertIn("verifies the XAdES", report["disclaimer"])
        self.assertNotIn("does not verify cryptographic signatures", report["disclaimer"])
        self.assertIn("Security Features", report["scope"])
        markdown = result.report_markdown.decode()
        self.assertIn("verifies the XAdES", markdown)
        self.assertNotIn("does not verify cryptographic signatures", markdown)
        self.assertIn("BR-KSA-09", markdown)
        self.assertIn("p.49", markdown)
        json.loads(result.report_json)

    def test_correct_and_revalidate_returns_copy(self):
        payload = to_bytes(build_mutated(next(m for m in MUTATIONS if m.mutation_id == "wrong-bt109"), 0))
        result = DemoService().correct_and_revalidate(display_filename="i.xml", payload=payload, validation_date=VALIDATION_DATE, approved=True)
        self.assertIsNotNone(result.corrected_xml)
        self.assertTrue(result.report["selected_checks_pass"])


class StreamlitSmokeTests(unittest.TestCase):
    def test_app_renders(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60)
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("ZATCA" in m.value for m in app.markdown))

    def test_removing_the_sample_clears_the_previous_report(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60)
        app.run()
        sample = next(option for option in app.selectbox[0].options if option.startswith("with_errors/"))
        app.selectbox[0].set_value(sample).run()
        app.checkbox[0].check().run()
        app.button[0].click().run()
        self.assertIn("demo_result", app.session_state)
        self.assertTrue(any(s.value == "Download report" for s in app.subheader))
        app.selectbox[0].set_value("—").run()
        self.assertNotIn("demo_result", app.session_state)
        self.assertFalse(any(s.value in {"Download report", "Compliance summary"} for s in app.subheader))


if __name__ == "__main__":
    unittest.main()
