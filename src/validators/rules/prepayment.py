"""Prepayment adjustment lines (BR-KSA-73 to BR-KSA-82)."""

from __future__ import annotations

from decimal import Decimal

from src.validators.context import InvoiceContext, money, to_decimal
from src.validators.registry import rule


ZERO = Decimal("0")
DOCREF = "cac:DocumentReference"
SUB = "cac:TaxTotal/cac:TaxSubtotal"


def prepaid_amount(c: InvoiceContext) -> Decimal | None:
    return c.amount("cac:LegalMonetaryTotal/cbc:PrepaidAmount")


def has_prepaid(c: InvoiceContext) -> bool:
    value = prepaid_amount(c)
    return value is not None and value > 0


def typed_lines(c: InvoiceContext):
    return [line for line in c.lines() if c.text(f"{DOCREF}/cbc:DocumentTypeCode", line)]


@rule(
    "BR-KSA-73",
    applies=has_prepaid,
    note="Applied when BT-113 is greater than zero; a zero PrepaidAmount is treated as no prepayment.",
)
def ksa_73(c):
    lines = c.prepayment_lines()
    if not lines:
        return ["PrepaidAmount (BT-113) is provided but no invoice line carries prepayment document reference data."]
    problems = []
    for line in lines:
        name = c.line_name(line)
        for path, label in (("cbc:ID", "Prepayment ID (KSA-26)"), ("cbc:IssueDate", "Prepayment issue date (KSA-28)"), ("cbc:IssueTime", "Prepayment issue time (KSA-29)"), ("cbc:DocumentTypeCode", "Prepayment document type code (KSA-30)")):
            if not c.text(f"{DOCREF}/{path}", line):
                problems.append(f"{name}: {label} is missing.")
    return problems


@rule("BR-KSA-74", applies=lambda c: bool(typed_lines(c)))
def ksa_74(c):
    return [
        f"{c.line_name(line)}: prepayment document type code is {c.text(f'{DOCREF}/cbc:DocumentTypeCode', line)!r}; must be '386'."
        for line in typed_lines(c)
        if c.text(f"{DOCREF}/cbc:DocumentTypeCode", line) != "386"
    ]


@rule("BR-KSA-75", applies=lambda c: bool(typed_lines(c)))
def ksa_75(c):
    problems = []
    for line in typed_lines(c):
        for path, label in (("cbc:TaxableAmount", "KSA-31"), ("cbc:TaxAmount", "KSA-32"), ("cac:TaxCategory/cbc:ID", "KSA-33"), ("cac:TaxCategory/cbc:Percent", "KSA-34")):
            if not c.text(f"{SUB}/{path}", line):
                problems.append(f"{c.line_name(line)}: prepayment {label} is missing.")
    return problems


def _prepayment_rate_zero(c: InvoiceContext, code: str) -> list[str]:
    problems = []
    for line in c.lines():
        for node in c.nodes(SUB, line):
            if c.text("cac:TaxCategory/cbc:ID", node) == code and (c.amount("cac:TaxCategory/cbc:Percent", node) or ZERO) != ZERO:
                problems.append(f"{c.line_name(line)}: prepayment category {code} rate must be 0.")
    return problems


def _prepayment_category(code):
    return lambda c: any(c.text("cac:TaxCategory/cbc:ID", n) == code for line in c.lines() for n in c.nodes(SUB, line))


@rule("BR-KSA-76", applies=_prepayment_category("Z"))
def ksa_76(c):
    return _prepayment_rate_zero(c, "Z")


@rule("BR-KSA-77", applies=_prepayment_category("E"))
def ksa_77(c):
    return _prepayment_rate_zero(c, "E")


@rule("BR-KSA-78", applies=_prepayment_category("O"))
def ksa_78(c):
    return _prepayment_rate_zero(c, "O")


@rule("BR-KSA-79", applies=lambda c: c.exists(f"cac:InvoiceLine/{SUB}"))
def ksa_79(c):
    problems = []
    for line in c.lines():
        for node in c.nodes(SUB, line):
            taxable = c.amount("cbc:TaxableAmount", node)
            rate = c.amount("cac:TaxCategory/cbc:Percent", node)
            tax = c.amount("cbc:TaxAmount", node)
            if None in (taxable, rate, tax):
                continue
            expected = money(taxable * rate / Decimal(100))
            if tax != expected:
                problems.append(f"{c.line_name(line)}: KSA-32 {tax} != KSA-31 x KSA-34 / 100 = {expected}.")
    return problems


@rule("BR-KSA-80", applies=has_prepaid)
def ksa_80(c):
    total = ZERO
    for line in c.lines():
        for node in c.nodes(SUB, line):
            total += (c.amount("cbc:TaxableAmount", node) or ZERO) + (c.amount("cbc:TaxAmount", node) or ZERO)
    declared = prepaid_amount(c)
    expected = money(total)
    return [] if declared == expected else [f"BT-113 {declared} != Σ(KSA-31 + KSA-32) = {expected}."]


ZERO_FIELDS = (
    "cac:Price/cbc:PriceAmount",
    "cac:AllowanceCharge/cbc:Amount",
    "cbc:LineExtensionAmount",
    "cac:TaxTotal/cbc:TaxAmount",
    "cac:TaxTotal/cbc:RoundingAmount",
)


@rule("BR-KSA-82", applies=lambda c: bool(typed_lines(c)))
def ksa_82(c):
    problems = []
    for line in typed_lines(c):
        for path in ZERO_FIELDS:
            for value in c.texts(path, line):
                if value is not None and to_decimal(value) != ZERO:
                    problems.append(f"{c.line_name(line)}: {path} is {value}; must be 0 on a prepayment line.")
    return problems
