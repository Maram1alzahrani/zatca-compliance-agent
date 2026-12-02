import tempfile
import unittest
from pathlib import Path

from lxml import etree

from src.corrections import CorrectionEngine
from src.datasets.builder import to_bytes
from src.datasets.mutations import MUTATIONS, build_mutated
from src.security import invoice_hash, xades
from src.security.qr import QrError, decode_tlv, encode_tlv
from src.validators import CheckStatus, validate_bytes, validate_invoice
from tests.helpers import VALIDATION_DATE, scenario_bytes

ROOT = Path(__file__).resolve().parents[1]
SDK_SIGNED = sorted((ROOT / "external_fixtures" / "zatca_sdk" / "interop").glob("*.sdk-signed.xml"))


def statuses(payload: bytes) -> dict[str, str]:
    report = validate_bytes(payload, validation_date=VALIDATION_DATE)
    return {c.rule_id: c.status.value for c in report.checks if c.rule_id.startswith("SFIS")}


@unittest.skipUnless(SDK_SIGNED, "SDK-signed fixtures not generated (scripts/run_sdk_signature_interop.py)")
class SdkSignedFixtureTests(unittest.TestCase):
    """Invoices signed by the official ZATCA SDK 3.0.8 with its test certificate."""

    def test_engine_verifies_every_sdk_stamp(self):
        for path in SDK_SIGNED:
            with self.subTest(path.name):
                result = statuses(path.read_bytes())
                for rule_id in ("SFIS-STAMP-STRUCTURE", "SFIS-STAMP-ALGORITHMS", "SFIS-STAMP-INVOICE-DIGEST", "SFIS-STAMP-PROPERTIES-DIGEST", "SFIS-STAMP-SIGNATURE-VALUE", "SFIS-STAMP-SIGNING-CERT"):
                    self.assertEqual(result[rule_id], "PASS", rule_id)

    def test_invoice_hash_equals_the_sdk_digest(self):
        for path in SDK_SIGNED:
            root = etree.parse(str(path)).getroot()
            declared = root.xpath("string(//ds:Reference[@URI='']/ds:DigestValue)", namespaces=xades.NSX)
            self.assertEqual(invoice_hash(root), declared.strip(), path.name)

    def test_legacy_qr_layout_is_explained(self):
        report = validate_invoice(SDK_SIGNED[0], validation_date=VALIDATION_DATE)
        qr = next(c for c in report.checks if c.rule_id == "SFIS-QR-STAMP-FIELDS")
        self.assertEqual(qr.status, CheckStatus.FAIL)
        self.assertIn("SDK 3.0.8 layout", qr.details[0])

    def test_tampering_an_sdk_signed_invoice_is_detected(self):
        raw = SDK_SIGNED[0].read_text(encoding="utf-8").replace("Example Trading Co.</cbc:RegistrationName>", "Other Co.</cbc:RegistrationName>")
        self.assertEqual(statuses(raw.encode())["SFIS-STAMP-INVOICE-DIGEST"], "FAIL")


class EngineSignedTests(unittest.TestCase):
    def test_simplified_samples_are_really_signed(self):
        result = statuses(scenario_bytes("simplified_invoice"))
        self.assertTrue(all(v == "PASS" for k, v in result.items()), result)
        self.assertEqual(len(result), 9)

    def test_unsigned_standard_invoice_skips_stamp_checks(self):
        result = statuses(scenario_bytes("standard_invoice"))
        self.assertEqual(result["SFIS-STAMP-SIGNATURE-VALUE"], "NOT_APPLICABLE")
        self.assertEqual(result["SFIS-QR-INVOICE-FIELDS"], "PASS")

    def test_corrections_refused_on_stamped_invoice(self):
        mutation = next(m for m in MUTATIONS if m.mutation_id == "wrong-bt115")
        root = build_mutated(mutation.__class__(mutation.mutation_id, mutation.target, "simplified_invoice", mutation.description, mutation.apply), 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.xml"
            path.write_bytes(to_bytes(root))
            proposal = CorrectionEngine().propose(path, validate_invoice(path, validation_date=VALIDATION_DATE))
            self.assertFalse(proposal.eligible)
            self.assertTrue(any("re-sign" in r.suggested_action for r in proposal.recommendations))


class QrTests(unittest.TestCase):
    def test_round_trip_and_errors(self):
        text = encode_tlv({1: "متجر", 2: "300000000000003", 6: b"\x01" * 32})
        self.assertEqual(decode_tlv(text)[1].decode(), "متجر")
        with self.assertRaises(QrError):
            decode_tlv("AQVBYmM=")
        with self.assertRaises(QrError):
            decode_tlv("not base64!")


if __name__ == "__main__":
    unittest.main()
