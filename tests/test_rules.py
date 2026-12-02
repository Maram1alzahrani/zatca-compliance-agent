import unittest
from decimal import Decimal

from src.datasets.builder import to_bytes
from src.datasets.mutations import MUTATIONS, build_mutated
from src.datasets.scenarios import SCENARIOS
from src.validators import CheckStatus, implemented_rule_ids, validate_bytes
from src.validators.context import money
from src.validators.rules.formats import character_limits, dd_path_to_xpath
from tests.helpers import VALIDATION_DATE, failed_ids, scenario_bytes


class ConformingDocumentTests(unittest.TestCase):
    def test_every_scenario_passes_every_rule(self):
        for name in SCENARIOS:
            for seed in range(3):
                with self.subTest(name=name, seed=seed):
                    report = validate_bytes(scenario_bytes(name, seed), validation_date=VALIDATION_DATE)
                    problems = [(c.rule_id, c.details) for c in report.checks if c.status in (CheckStatus.FAIL, CheckStatus.NOT_RUN)]
                    self.assertEqual(problems, [])

    def test_profile_is_detected(self):
        report = validate_bytes(scenario_bytes("simplified_credit_note"), validation_date=VALIDATION_DATE)
        self.assertEqual(report.profile.type_code, "381")
        self.assertEqual(report.profile.subtype, "02")
        self.assertEqual(report.profile.data_dictionary_column, "simplified_credit_note")


class MutationTests(unittest.TestCase):
    def test_each_mutation_triggers_its_target_rule(self):
        for mutation in MUTATIONS:
            for seed in (0, 2):
                with self.subTest(mutation=mutation.mutation_id, seed=seed):
                    self.assertIn(mutation.target, failed_ids(to_bytes(build_mutated(mutation, seed))))

    def test_every_implemented_rule_has_a_negative_test(self):
        targets = {m.target for m in MUTATIONS}
        self.assertEqual(set(implemented_rule_ids()) - targets, set())


class SpecificRuleTests(unittest.TestCase):
    def test_half_up_rounding_examples_from_section_10(self):
        self.assertEqual(money(Decimal("123.4949")), Decimal("123.49"))
        self.assertEqual(money(Decimal("123.4951")), Decimal("123.50"))
        self.assertEqual(money(Decimal("0.125")), Decimal("0.13"))

    def test_standard_rules_do_not_apply_to_simplified(self):
        report = validate_bytes(scenario_bytes("simplified_invoice"), validation_date=VALIDATION_DATE)
        status = {c.rule_id: c.status for c in report.checks}
        for rule_id in ("BR-KSA-42", "BR-KSA-15", "BR-KSA-52", "BR-10"):
            self.assertIs(status[rule_id], CheckStatus.NOT_APPLICABLE, rule_id)
        self.assertIs(status["BR-KSA-60"], CheckStatus.PASS)

    def test_issue_date_in_future_fails(self):
        payload = scenario_bytes().replace(b"<cbc:IssueDate>2026-11-20<", b"<cbc:IssueDate>2026-12-20<")
        self.assertIn("BR-KSA-04", failed_ids(payload))

    def test_malformed_xml_marks_rules_not_run(self):
        report = validate_bytes(b"<Invoice><broken>", validation_date=VALIDATION_DATE)
        self.assertFalse(report.selected_checks_pass)
        self.assertEqual(report.checks[0].status, CheckStatus.FAIL)
        self.assertTrue(all(c.status is CheckStatus.NOT_RUN for c in report.checks[1:]))

    def test_every_check_cites_a_zatca_page(self):
        report = validate_bytes(scenario_bytes(), validation_date=VALIDATION_DATE)
        for check in report.checks:
            self.assertIsNotNone(check.source, check.rule_id)
            self.assertTrue(check.source.url.startswith("https://zatca.gov.sa/"))
            self.assertIsNotNone(check.source.pdf_page)


class DataDictionaryLimitTests(unittest.TestCase):
    def test_paths_translate(self):
        self.assertEqual(dd_path_to_xpath("cac:AccountingSupplierParty / cac:Party / cac:PostalAddress / cbc:StreetName"), "cac:AccountingSupplierParty/cac:Party/cac:PostalAddress/cbc:StreetName")
        self.assertEqual(dd_path_to_xpath('cac:AllowanceCharge/cbc:AllowanceChargeReason With cbc:ChargeIndicator="true"'), "cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:AllowanceChargeReason")
        self.assertEqual(dd_path_to_xpath("cac:InvoiceLine / cbc:InvoicedQuantity @ unitCode"), "cac:InvoiceLine/cbc:InvoicedQuantity/@unitCode")

    def test_limits_loaded_from_dictionary(self):
        limits = {xpath: maximum for xpath, _, _, _, maximum in character_limits()}
        self.assertEqual(limits["cbc:ID"], 127)
        self.assertEqual(limits["cac:InvoiceLine/cbc:ID"], 6)
        self.assertGreaterEqual(len(limits), 30)


if __name__ == "__main__":
    unittest.main()
