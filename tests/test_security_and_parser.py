import base64
import unittest

from lxml import etree

from src.datasets.builder import build_invoice, chain, to_bytes
from src.datasets.scenarios import SCENARIOS
from src.parsers import parse_bytes
from src.security import INITIAL_PIH, decode_pih, invoice_hash, matches_previous


class HashTests(unittest.TestCase):
    def test_initial_pih_is_base64_of_hex_sha256_of_zero(self):
        self.assertEqual(base64.b64decode(INITIAL_PIH).decode(), "5feceb66ffc86f38d952786c6d696c79c2dbc239dd4e91b46729d73a27fb57e9")
        self.assertTrue(decode_pih(INITIAL_PIH)[0])
        self.assertFalse(decode_pih("aGVsbG8=")[0])

    def test_chain_links_and_tamper_breaks_it(self):
        roots = chain([SCENARIOS["standard_invoice"](i) for i in range(3)])
        for previous, current in zip(roots, roots[1:]):
            pih = current.xpath("//*[local-name()='EmbeddedDocumentBinaryObject']")[0].text
            self.assertTrue(matches_previous(pih, previous))
        tampered = etree.fromstring(to_bytes(roots[0]).replace(b">2<", b">3<", 1))
        pih = roots[1].xpath("//*[local-name()='EmbeddedDocumentBinaryObject']")[0].text
        self.assertFalse(matches_previous(pih, tampered))

    def test_hash_ignores_qr_signature_and_extensions(self):
        root = build_invoice(SCENARIOS["simplified_invoice"](0))
        before = invoice_hash(root)
        qr = root.xpath("//*[local-name()='AdditionalDocumentReference'][*[local-name()='ID']='QR']//*[local-name()='EmbeddedDocumentBinaryObject']")[0]
        qr.text = base64.b64encode(b"different").decode()
        self.assertEqual(before, invoice_hash(root))


class ParserHardeningTests(unittest.TestCase):
    def test_doctype_and_entities_rejected(self):
        xxe = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><Invoice>&e;</Invoice>'
        outcome = parse_bytes(xxe)
        self.assertIsNone(outcome.invoice)
        self.assertIn("DOCTYPE", outcome.error)

    def test_wrong_root_rejected(self):
        outcome = parse_bytes(b'<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"/>')
        self.assertIsNone(outcome.invoice)

    def test_oversized_input_rejected(self):
        self.assertIsNotNone(parse_bytes(b" " * (6 * 1024 * 1024)).error)

    def test_summary_fields(self):
        invoice = parse_bytes(to_bytes(build_invoice(SCENARIOS["standard_invoice"](0)))).invoice
        self.assertEqual(invoice.invoice_type_code, "388")
        self.assertEqual(invoice.invoice_counter, "1")
        self.assertEqual(invoice.seller.building_number, "1234")


if __name__ == "__main__":
    unittest.main()
