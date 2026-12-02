"""Named, rule-conforming invoice scenarios covering every KSA document type."""

from __future__ import annotations

from decimal import Decimal as D

from src.datasets.builder import DocAllowanceCharge, InvoiceSpec, Line, Party, Prepayment


def _lines(seed: int) -> list[Line]:
    base = [
        Line("Laptop stand", D("2"), D("150.00")),
        Line("USB-C cable", D("3"), D("24.99")),
        Line("Annual support", D("1"), D("1200.00"), allowance=D("100.00")),
        Line("Paper box", D("10"), D("80.00"), base_quantity=D("4")),
        Line("Installation", D("1"), D("300.00"), charge=D("25.00")),
    ]
    rotated = base[seed % len(base):] + base[: seed % len(base)]
    return rotated[: 2 + seed % 3]


def standard_invoice(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    return InvoiceSpec(number=f"STD-{seed:05d}", issue_date=date, issue_time="10:15:30", supply_date=date, lines=_lines(seed))


def simplified_invoice(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    return InvoiceSpec(
        number=f"SIM-{seed:05d}",
        issue_date=date,
        issue_time="18:42:05",
        transaction="0200000",
        buyer=Party("Walk-in customer", None, include_address=False),
        lines=_lines(seed),
    )


def standard_credit_note(seed: int = 0, date: str = "2026-11-21") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"CRN-{seed:05d}"
    spec.type_code = "381"
    spec.billing_reference = f"STD-{seed:05d}"
    spec.note_reason = "Returned goods"
    spec.supply_date = None
    return spec


def standard_debit_note(seed: int = 0, date: str = "2026-11-21") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"DBN-{seed:05d}"
    spec.type_code = "383"
    spec.billing_reference = f"STD-{seed:05d}"
    spec.note_reason = "Price adjustment"
    spec.supply_date = None
    spec.lines = spec.lines[:1]
    return spec


def simplified_credit_note(seed: int = 0, date: str = "2026-11-21") -> InvoiceSpec:
    spec = simplified_invoice(seed, date)
    spec.number = f"SCR-{seed:05d}"
    spec.type_code = "381"
    spec.billing_reference = f"SIM-{seed:05d}"
    spec.note_reason = "Cancelled order"
    return spec


def simplified_debit_note(seed: int = 0, date: str = "2026-11-21") -> InvoiceSpec:
    spec = simplified_invoice(seed, date)
    spec.number = f"SDB-{seed:05d}"
    spec.type_code = "383"
    spec.billing_reference = f"SIM-{seed:05d}"
    spec.note_reason = "Additional delivery fee"
    spec.lines = spec.lines[:1]
    return spec


def prepayment_invoice(seed: int = 0, date: str = "2026-11-10") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"PRE-{seed:05d}"
    spec.type_code = "386"
    spec.supply_date = None
    spec.lines = [Line("Advance payment", D("1"), D("1000.00"))]
    return spec


def final_invoice_with_prepayment(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"FIN-{seed:05d}"
    spec.lines = [Line("Project delivery", D("1"), D("3000.00"))]
    spec.prepayment = Prepayment(f"PRE-{seed:05d}", "2026-11-10", "10:15:30", D("1000.00"))
    return spec


def export_zero_rated(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"EXP-{seed:05d}"
    spec.transaction = "0100100"
    spec.buyer = Party("Gulf Importers FZE", None, "OTH", "AE998877", "Sheikh Zayed Road", "77", "Trade Centre", "Dubai", "00000", "AE")
    spec.lines = [Line("Dates export carton", D("40"), D("55.00"), category="Z", rate=D("0.00"))]
    spec.exemption = {"Z": ("VATEX-SA-32", "Export of goods")}
    return spec


def mixed_categories(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"MIX-{seed:05d}"
    spec.lines = [
        Line("Consulting hours", D("5"), D("400.00")),
        Line("Life insurance premium", D("1"), D("900.00"), category="E", rate=D("0.00")),
        Line("Government fee pass-through", D("1"), D("120.00"), category="O", rate=D("0.00")),
    ]
    spec.exemption = {
        "E": ("VATEX-SA-29-7", "Life insurance services mentioned in Article 29 of the VAT Regulations"),
        "O": ("VATEX-SA-OOS", "Government fee collected on behalf of the authority"),
    }
    return spec


def with_document_allowance_and_charge(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"ACH-{seed:05d}"
    spec.allowances_charges = [
        DocAllowanceCharge(False, D("50.00"), reason="Loyalty discount"),
        DocAllowanceCharge(True, D("30.00"), reason="Freight", reason_code="FC"),
    ]
    return spec


def simplified_summary(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = simplified_invoice(seed, date)
    spec.number = f"SUM-{seed:05d}"
    spec.transaction = "0200010"
    spec.buyer = Party("Monthly account customer", None, include_address=False)
    spec.supply_date = "2026-11-01"
    spec.supply_end_date = "2026-11-19"
    return spec


def line_allowance_charge(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"LAC-{seed:05d}"
    spec.lines = [
        Line("Annual support", D("1"), D("1200.00"), allowance=D("100.00")),
        Line("Installation", D("1"), D("300.00"), charge=D("25.00")),
        Line("Paper box", D("10"), D("80.00"), base_quantity=D("4")),
    ]
    return spec


def simplified_private_education(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = simplified_invoice(seed, date)
    spec.number = f"EDU-{seed:05d}"
    spec.buyer = Party("Saudi citizen student", None, "NAT", "1012345678", include_address=False)
    spec.lines = [Line("Tuition fee term 1", D("1"), D("15000.00"), category="Z", rate=D("0.00"))]
    spec.exemption = {"Z": ("VATEX-SA-EDU", "Private education to citizen")}
    return spec


def foreign_currency(seed: int = 0, date: str = "2026-11-20") -> InvoiceSpec:
    spec = standard_invoice(seed, date)
    spec.number = f"USD-{seed:05d}"
    spec.currency = "USD"
    return spec


SCENARIOS = {
    "standard_invoice": standard_invoice,
    "simplified_invoice": simplified_invoice,
    "standard_credit_note": standard_credit_note,
    "standard_debit_note": standard_debit_note,
    "simplified_credit_note": simplified_credit_note,
    "simplified_debit_note": simplified_debit_note,
    "prepayment_invoice": prepayment_invoice,
    "final_invoice_with_prepayment": final_invoice_with_prepayment,
    "export_zero_rated": export_zero_rated,
    "mixed_categories": mixed_categories,
    "with_document_allowance_and_charge": with_document_allowance_and_charge,
    "simplified_summary": simplified_summary,
    "line_allowance_charge": line_allowance_charge,
    "simplified_private_education": simplified_private_education,
    "foreign_currency": foreign_currency,
}
