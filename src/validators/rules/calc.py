"""Calculations, VAT categories, allowances and charges.

Arithmetic follows sections 9 (Calculation) and 10 (Rounding, half-up) of the
ZATCA XML Implementation Standard v1.2 and uses Decimal throughout.
"""

from __future__ import annotations

from decimal import Decimal

from src.validators.catalog import code_lists
from src.validators.context import InvoiceContext, money, to_decimal
from src.validators.registry import rule
from src.validators.result import Coverage


ZERO = Decimal("0")
TOTALS = "cac:LegalMonetaryTotal"
BT110 = "cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount"


def _sum(c: InvoiceContext, nodes, path: str) -> Decimal:
    total = ZERO
    for node in nodes:
        value = c.amount(path, node)
        if value is not None:
            total += value
    return total


def _require(values: dict[str, Decimal | None]) -> list[str]:
    return [f"{name} is missing or not a decimal." for name, value in values.items() if value is None]


def _line_category(c: InvoiceContext, line) -> str | None:
    return c.text("cac:Item/cac:ClassifiedTaxCategory/cbc:ID", line)


def _line_rate(c: InvoiceContext, line) -> Decimal | None:
    return c.amount("cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", line)


def _ac_category(c: InvoiceContext, node) -> str | None:
    return c.text("cac:TaxCategory/cbc:ID", node)


def _ac_rate(c: InvoiceContext, node) -> Decimal | None:
    return c.amount("cac:TaxCategory/cbc:Percent", node)


def has_lines(c: InvoiceContext) -> bool:
    return bool(c.lines())


def has_totals(c: InvoiceContext) -> bool:
    return c.exists(TOTALS)


# ---------------------------------------------------------------- BR-CO document totals
@rule("BR-CO-04", applies=has_lines)
def br_co_04(c):
    return [f"{c.line_name(line)}: Invoiced item VAT category code (BT-151) is missing." for line in c.lines() if not _line_category(c, line)]


@rule("BR-CO-10", applies=lambda c: has_totals(c) and has_lines(c))
def br_co_10(c):
    declared = c.amount(f"{TOTALS}/cbc:LineExtensionAmount")
    if declared is None:
        return ["Sum of Invoice line net amount (BT-106) is missing."]
    expected = money(_sum(c, c.lines(), "cbc:LineExtensionAmount"))
    return [] if declared == expected else [f"BT-106 {declared} != sum of BT-131 {expected}."]


@rule("BR-CO-11", applies=lambda c: has_totals(c) and (bool(c.doc_allowances()) or c.exists(f"{TOTALS}/cbc:AllowanceTotalAmount")))
def br_co_11(c):
    declared = c.amount(f"{TOTALS}/cbc:AllowanceTotalAmount")
    expected = money(_sum(c, c.doc_allowances(), "cbc:Amount"))
    if declared is None:
        return [f"Sum of allowances on document level (BT-107) is missing; expected {expected}."]
    return [] if declared == expected else [f"BT-107 {declared} != sum of BT-92 {expected}."]


@rule("BR-CO-12", applies=lambda c: has_totals(c) and (bool(c.doc_charges()) or c.exists(f"{TOTALS}/cbc:ChargeTotalAmount")))
def br_co_12(c):
    declared = c.amount(f"{TOTALS}/cbc:ChargeTotalAmount")
    expected = money(_sum(c, c.doc_charges(), "cbc:Amount"))
    if declared is None:
        return [f"Sum of charges on document level (BT-108) is missing; expected {expected}."]
    return [] if declared == expected else [f"BT-108 {declared} != sum of BT-99 {expected}."]


@rule("BR-CO-13", applies=has_totals)
def br_co_13(c):
    declared = c.amount(f"{TOTALS}/cbc:TaxExclusiveAmount")
    if declared is None:
        return ["Invoice total amount without VAT (BT-109) is missing."]
    lines = _sum(c, c.lines(), "cbc:LineExtensionAmount")
    allowances = c.amount(f"{TOTALS}/cbc:AllowanceTotalAmount") or ZERO
    charges = c.amount(f"{TOTALS}/cbc:ChargeTotalAmount") or ZERO
    expected = money(lines - allowances + charges)
    return [] if declared == expected else [f"BT-109 {declared} != Σ BT-131 - BT-107 + BT-108 = {expected}."]


@rule("BR-CO-14", applies=lambda c: bool(c.subtotals()))
def br_co_14(c):
    declared = c.amount(BT110)
    if declared is None:
        return ["Invoice total VAT amount (BT-110) is missing from the TaxTotal that carries the breakdown."]
    expected = money(_sum(c, c.subtotals(), "cbc:TaxAmount"))
    return [] if declared == expected else [f"BT-110 {declared} != Σ BT-117 {expected}."]


@rule("BR-CO-15", applies=has_totals)
def br_co_15(c):
    values = {
        "BT-112": c.amount(f"{TOTALS}/cbc:TaxInclusiveAmount"),
        "BT-109": c.amount(f"{TOTALS}/cbc:TaxExclusiveAmount"),
        "BT-110": c.amount(BT110),
    }
    missing = _require(values)
    if missing:
        return missing
    expected = money(values["BT-109"] + values["BT-110"])
    return [] if values["BT-112"] == expected else [f"BT-112 {values['BT-112']} != BT-109 + BT-110 = {expected}."]


@rule("BR-CO-16", applies=has_totals)
def br_co_16(c):
    values = {
        "BT-115": c.amount(f"{TOTALS}/cbc:PayableAmount"),
        "BT-112": c.amount(f"{TOTALS}/cbc:TaxInclusiveAmount"),
    }
    missing = _require(values)
    if missing:
        return missing
    prepaid = c.amount(f"{TOTALS}/cbc:PrepaidAmount") or ZERO
    rounding = c.amount(f"{TOTALS}/cbc:PayableRoundingAmount") or ZERO
    expected = money(values["BT-112"] - prepaid + rounding)
    return [] if values["BT-115"] == expected else [f"BT-115 {values['BT-115']} != BT-112 - BT-113 + BT-114 = {expected}."]


@rule("BR-CO-17", applies=lambda c: bool(c.subtotals()))
def br_co_17(c):
    problems = []
    for index, node in enumerate(c.subtotals(), 1):
        taxable = c.amount("cbc:TaxableAmount", node)
        rate = c.amount("cac:TaxCategory/cbc:Percent", node)
        tax = c.amount("cbc:TaxAmount", node)
        if None in (taxable, rate, tax):
            continue  # presence is BR-45/46/48
        expected = money(taxable * rate / Decimal(100))
        if tax != expected:
            problems.append(f"breakdown {index}: BT-117 {tax} != BT-116 x BT-119 / 100 = {expected}.")
    return problems


@rule("BR-CO-18")
def br_co_18(c):
    return [] if c.subtotals() else ["No VAT breakdown (BG-23, cac:TaxTotal/cac:TaxSubtotal) is present."]


@rule("BR-45", applies=lambda c: bool(c.subtotals()))
def br_45(c):
    return [f"breakdown {i}: VAT category taxable amount (BT-116) is missing." for i, n in enumerate(c.subtotals(), 1) if not c.text("cbc:TaxableAmount", n)]


@rule("BR-46", applies=lambda c: bool(c.subtotals()))
def br_46(c):
    return [f"breakdown {i}: VAT category tax amount (BT-117) is missing." for i, n in enumerate(c.subtotals(), 1) if not c.text("cbc:TaxAmount", n)]


@rule("BR-47", applies=lambda c: bool(c.subtotals()))
def br_47(c):
    return [f"breakdown {i}: VAT category code (BT-118) is missing." for i, n in enumerate(c.subtotals(), 1) if not c.text("cac:TaxCategory/cbc:ID", n)]


@rule("BR-48", applies=lambda c: bool(c.subtotals()))
def br_48(c):
    return [
        f"breakdown {i}: VAT category rate (BT-119) is missing."
        for i, n in enumerate(c.subtotals(), 1)
        if c.text("cac:TaxCategory/cbc:ID", n) != "O" and not c.text("cac:TaxCategory/cbc:Percent", n)
    ]


# ---------------------------------------------------------------- line calculations
@rule("BR-KSA-EN16931-11", applies=has_lines)
def ksa_en_11(c):
    problems = []
    for line in c.lines():
        quantity = c.amount("cbc:InvoicedQuantity", line)
        price = c.amount("cac:Price/cbc:PriceAmount", line)
        base = c.amount("cac:Price/cbc:BaseQuantity", line)
        declared = c.amount("cbc:LineExtensionAmount", line)
        if None in (quantity, price, declared):
            continue  # presence is BR-22/24/26
        base = Decimal(1) if base is None else base
        if base <= 0:
            continue  # BR-KSA-EN16931-12
        charges = _sum(c, c.line_charges(line), "cbc:Amount")
        allowances = _sum(c, c.line_allowances(line), "cbc:Amount")
        # Section 9.3: the price x quantity part is rounded to two decimals first.
        expected = money(money(price / base * quantity) + charges - allowances)
        if declared != expected:
            problems.append(f"{c.line_name(line)}: BT-131 {declared} != BT-129 x (BT-146 / BT-149) + BT-141 - BT-136 = {expected}.")
    return problems


@rule("BR-KSA-EN16931-12", applies=lambda c: c.exists("cac:InvoiceLine/cac:Price/cbc:BaseQuantity"))
def ksa_en_12(c):
    problems = []
    for line in c.lines():
        raw = c.text("cac:Price/cbc:BaseQuantity", line)
        if raw is None:
            continue
        value = to_decimal(raw)
        if value is None or value <= 0:
            problems.append(f"{c.line_name(line)}: base quantity (BT-149) {raw!r} must be a positive number above zero.")
    return problems


@rule("BR-KSA-EN16931-07", applies=lambda c: c.exists("cac:InvoiceLine/cac:Price/cac:AllowanceCharge/cbc:BaseAmount"))
def ksa_en_07(c):
    problems = []
    for line in c.lines():
        node = c.nodes("cac:Price/cac:AllowanceCharge", line)
        if not node:
            continue
        gross = c.amount("cbc:BaseAmount", node[0])
        discount = c.amount("cbc:Amount", node[0]) or ZERO
        net = c.amount("cac:Price/cbc:PriceAmount", line)
        if gross is None or net is None:
            continue
        if net != gross - discount:
            problems.append(f"{c.line_name(line)}: BT-146 {net} != BT-148 {gross} - BT-147 {discount}.")
    return problems


@rule("BR-KSA-51", applies=lambda c: c.exists("cac:InvoiceLine/cac:TaxTotal/cbc:RoundingAmount"))
def ksa_51(c):
    problems = []
    for line in c.lines():
        with_vat = c.amount("cac:TaxTotal/cbc:RoundingAmount", line)
        vat = c.amount("cac:TaxTotal/cbc:TaxAmount", line)
        net = c.amount("cbc:LineExtensionAmount", line)
        if None in (with_vat, vat, net):
            continue
        expected = money(net + vat)
        if with_vat != expected:
            problems.append(f"{c.line_name(line)}: KSA-12 {with_vat} != BT-131 + KSA-11 = {expected}.")
    return problems


@rule("BR-KSA-52", applies=lambda c: c.is_standard and has_lines(c))
def ksa_52(c):
    return [f"{c.line_name(line)}: line VAT amount (KSA-11) is missing." for line in c.lines() if not c.text("cac:TaxTotal/cbc:TaxAmount", line)]


@rule("BR-KSA-53", applies=lambda c: c.is_standard and has_lines(c))
def ksa_53(c):
    return [f"{c.line_name(line)}: line amount with VAT (KSA-12) is missing." for line in c.lines() if not c.text("cac:TaxTotal/cbc:RoundingAmount", line)]


# ---------------------------------------------------------------- allowances and charges
def _all_ac(c: InvoiceContext):
    nodes = list(c.nodes("cac:AllowanceCharge"))
    for line in c.lines():
        nodes.extend(c.nodes("cac:AllowanceCharge", line))
    return nodes


@rule("BR-31", applies=lambda c: bool(c.doc_allowances()))
def br_31(c):
    return [f"document allowance {i}: amount (BT-92) is missing." for i, n in enumerate(c.doc_allowances(), 1) if not c.text("cbc:Amount", n)]


@rule("BR-32", applies=lambda c: bool(c.doc_allowances()))
def br_32(c):
    return [f"document allowance {i}: VAT category code (BT-95) is missing." for i, n in enumerate(c.doc_allowances(), 1) if not _ac_category(c, n)]


@rule("BR-36", applies=lambda c: bool(c.doc_charges()))
def br_36(c):
    return [f"document charge {i}: amount (BT-99) is missing." for i, n in enumerate(c.doc_charges(), 1) if not c.text("cbc:Amount", n)]


@rule("BR-37", applies=lambda c: bool(c.doc_charges()))
def br_37(c):
    return [f"document charge {i}: VAT category code (BT-102) is missing." for i, n in enumerate(c.doc_charges(), 1) if not _ac_category(c, n)]


@rule("BR-41", applies=lambda c: any(c.line_allowances(line) for line in c.lines()))
def br_41(c):
    return [f"{c.line_name(line)}: line allowance amount (BT-136) is missing." for line in c.lines() for n in c.line_allowances(line) if not c.text("cbc:Amount", n)]


@rule("BR-43", applies=lambda c: any(c.line_charges(line) for line in c.lines()))
def br_43(c):
    return [f"{c.line_name(line)}: line charge amount (BT-141) is missing." for line in c.lines() for n in c.line_charges(line) if not c.text("cbc:Amount", n)]


@rule("BR-KSA-19", applies=lambda c: bool(c.doc_charges()))
def ksa_19(c):
    return [f"document charge {i}: reason code (BT-105) is missing." for i, n in enumerate(c.doc_charges(), 1) if not c.text("cbc:AllowanceChargeReasonCode", n)]


@rule("BR-KSA-21", applies=lambda c: bool(c.doc_charges()))
def ksa_21(c):
    return [f"document charge {i}: reason (BT-104) is missing." for i, n in enumerate(c.doc_charges(), 1) if not c.text("cbc:AllowanceChargeReason", n)]


@rule("BR-KSA-20", applies=lambda c: any(c.line_charges(line) for line in c.lines()))
def ksa_20(c):
    return [f"{c.line_name(line)}: line charge reason code (BT-145) is missing." for line in c.lines() for n in c.line_charges(line) if not c.text("cbc:AllowanceChargeReasonCode", n)]


@rule("BR-KSA-22", applies=lambda c: any(c.line_charges(line) for line in c.lines()))
def ksa_22(c):
    return [f"{c.line_name(line)}: line charge reason (BT-144) is missing." for line in c.lines() for n in c.line_charges(line) if not c.text("cbc:AllowanceChargeReason", n)]


@rule("BR-KSA-F-02", applies=lambda c: bool(_all_ac(c)))
def ksa_f_02(c):
    problems = []
    for node in _all_ac(c):
        value = c.text("cbc:ChargeIndicator", node)
        if value not in {"true", "false"}:
            problems.append(f"{c.label(node)}: ChargeIndicator {value!r} must be 'true' or 'false'.")
    return problems


@rule("BR-KSA-EN16931-03", applies=lambda c: bool(_all_ac(c)))
def ksa_en_03(c):
    problems = []
    for node in _all_ac(c):
        amount = c.amount("cbc:Amount", node)
        base = c.amount("cbc:BaseAmount", node)
        percent = c.amount("cbc:MultiplierFactorNumeric", node)
        if None in (amount, base, percent):
            continue
        expected = money(base * percent / Decimal(100))
        if amount != expected:
            problems.append(f"{c.label(node)}: amount {amount} != base {base} x {percent} / 100 = {expected}.")
    return problems


@rule("BR-KSA-EN16931-04", applies=lambda c: bool(_all_ac(c)))
def ksa_en_04(c):
    return [f"{c.label(n)}: percentage given without base amount." for n in _all_ac(c) if c.exists("cbc:MultiplierFactorNumeric", n) and not c.exists("cbc:BaseAmount", n)]


@rule("BR-KSA-EN16931-05", applies=lambda c: bool(_all_ac(c)))
def ksa_en_05(c):
    return [f"{c.label(n)}: base amount given without percentage." for n in _all_ac(c) if c.exists("cbc:BaseAmount", n) and not c.exists("cbc:MultiplierFactorNumeric", n)]


# ---------------------------------------------------------------- VAT categories
def _category_used(c: InvoiceContext, code: str) -> bool:
    if any(_line_category(c, line) == code for line in c.lines()):
        return True
    return any(_ac_category(c, n) == code for n in c.doc_allowances() + c.doc_charges())


def _breakdowns(c: InvoiceContext, code: str):
    return [n for n in c.subtotals() if c.text("cac:TaxCategory/cbc:ID", n) == code]


def _expected_taxable(c: InvoiceContext, code: str, rate: Decimal | None) -> Decimal:
    def matches(category: str | None, node_rate: Decimal | None) -> bool:
        return category == code and (rate is None or node_rate == rate)

    lines = sum((c.amount("cbc:LineExtensionAmount", line) or ZERO for line in c.lines() if matches(_line_category(c, line), _line_rate(c, line))), ZERO)
    allowances = sum((c.amount("cbc:Amount", n) or ZERO for n in c.doc_allowances() if matches(_ac_category(c, n), _ac_rate(c, n))), ZERO)
    charges = sum((c.amount("cbc:Amount", n) or ZERO for n in c.doc_charges() if matches(_ac_category(c, n), _ac_rate(c, n))), ZERO)
    return money(lines - allowances + charges)


def _exactly_one_breakdown(c: InvoiceContext, code: str, label: str) -> list[str]:
    count = len(_breakdowns(c, code))
    return [] if count == 1 else [f"Expected exactly one VAT breakdown with category {code} ({label}); found {count}."]


def _taxable_check(c: InvoiceContext, code: str, by_rate: bool) -> list[str]:
    problems = []
    for node in _breakdowns(c, code):
        rate = c.amount("cac:TaxCategory/cbc:Percent", node) if by_rate else None
        declared = c.amount("cbc:TaxableAmount", node)
        if declared is None:
            continue
        expected = _expected_taxable(c, code, rate)
        if declared != expected:
            suffix = f" at rate {rate}" if by_rate else ""
            problems.append(f"{code} breakdown{suffix}: BT-116 {declared} != Σ lines - allowances + charges = {expected}.")
    return problems


def _zero_tax(c: InvoiceContext, code: str) -> list[str]:
    return [
        f"{code} breakdown: BT-117 {c.text('cbc:TaxAmount', n)} must be 0."
        for n in _breakdowns(c, code)
        if (c.amount("cbc:TaxAmount", n) or ZERO) != ZERO
    ]


def _line_rate_zero(c: InvoiceContext, code: str, if_exists: bool = False) -> list[str]:
    problems = []
    for line in c.lines():
        if _line_category(c, line) != code:
            continue
        raw = c.text("cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", line)
        if raw is None and if_exists:
            continue
        if to_decimal(raw) != ZERO:
            problems.append(f"{c.line_name(line)}: category {code} rate (BT-152) {raw!r} must be 0.")
    return problems


def _ac_rate_check(c: InvoiceContext, nodes, code: str, *, positive: bool, if_exists: bool = False, label: str) -> list[str]:
    problems = []
    for index, node in enumerate(nodes, 1):
        if _ac_category(c, node) != code:
            continue
        raw = c.text("cac:TaxCategory/cbc:Percent", node)
        if raw is None and if_exists:
            continue
        value = to_decimal(raw)
        ok = value is not None and (value > 0 if positive else value == 0)
        if not ok:
            requirement = "greater than zero" if positive else "0"
            problems.append(f"{label} {index}: category {code} rate {raw!r} must be {requirement}.")
    return problems


def used(code):
    return lambda c: _category_used(c, code)


def has_breakdown(code):
    return lambda c: bool(_breakdowns(c, code))


def ac_used(kind, code):
    def applies(c: InvoiceContext) -> bool:
        nodes = c.doc_allowances() if kind == "allowance" else c.doc_charges()
        return any(_ac_category(c, n) == code for n in nodes)

    return applies


def line_used(code):
    return lambda c: any(_line_category(c, line) == code for line in c.lines())


# Standard rated
@rule("BR-S-06", applies=ac_used("allowance", "S"))
def br_s_06(c):
    return _ac_rate_check(c, c.doc_allowances(), "S", positive=True, label="document allowance")


@rule("BR-S-07", applies=ac_used("charge", "S"))
def br_s_07(c):
    return _ac_rate_check(c, c.doc_charges(), "S", positive=True, label="document charge")


@rule("BR-S-08", applies=has_breakdown("S"))
def br_s_08(c):
    return _taxable_check(c, "S", by_rate=True)


@rule("BR-S-09", applies=has_breakdown("S"))
def br_s_09(c):
    problems = []
    for node in _breakdowns(c, "S"):
        taxable = c.amount("cbc:TaxableAmount", node)
        rate = c.amount("cac:TaxCategory/cbc:Percent", node)
        tax = c.amount("cbc:TaxAmount", node)
        if None in (taxable, rate, tax):
            continue
        expected = money(taxable * rate / Decimal(100))
        if tax != expected:
            problems.append(f"S breakdown at rate {rate}: BT-117 {tax} != {taxable} x {rate} / 100 = {expected}.")
    return problems


@rule("BR-S-10", applies=has_breakdown("S"))
def br_s_10(c):
    return [
        "S breakdown must not carry a VAT exemption reason code (BT-121) or text (BT-120)."
        for n in _breakdowns(c, "S")
        if c.exists("cac:TaxCategory/cbc:TaxExemptionReasonCode", n) or c.exists("cac:TaxCategory/cbc:TaxExemptionReason", n)
    ]


# Zero rated
@rule("BR-Z-01", applies=used("Z"))
def br_z_01(c):
    return _exactly_one_breakdown(c, "Z", "Zero rated")


@rule("BR-Z-05", applies=line_used("Z"))
def br_z_05(c):
    return _line_rate_zero(c, "Z")


@rule("BR-Z-06", applies=ac_used("allowance", "Z"))
def br_z_06(c):
    return _ac_rate_check(c, c.doc_allowances(), "Z", positive=False, label="document allowance")


@rule("BR-Z-07", applies=ac_used("charge", "Z"))
def br_z_07(c):
    return _ac_rate_check(c, c.doc_charges(), "Z", positive=False, label="document charge")


@rule("BR-Z-08", applies=has_breakdown("Z"))
def br_z_08(c):
    return _taxable_check(c, "Z", by_rate=False)


@rule("BR-Z-09", applies=has_breakdown("Z"))
def br_z_09(c):
    return _zero_tax(c, "Z")


# Exempt
@rule("BR-E-01", applies=used("E"))
def br_e_01(c):
    return _exactly_one_breakdown(c, "E", "Exempt from VAT")


@rule("BR-E-05", applies=line_used("E"))
def br_e_05(c):
    return _line_rate_zero(c, "E")


@rule("BR-E-06", applies=ac_used("allowance", "E"))
def br_e_06(c):
    return _ac_rate_check(c, c.doc_allowances(), "E", positive=False, label="document allowance")


@rule("BR-E-07", applies=ac_used("charge", "E"))
def br_e_07(c):
    return _ac_rate_check(c, c.doc_charges(), "E", positive=False, label="document charge")


@rule("BR-E-08", applies=has_breakdown("E"))
def br_e_08(c):
    return _taxable_check(c, "E", by_rate=False)


@rule("BR-E-09", applies=has_breakdown("E"))
def br_e_09(c):
    return _zero_tax(c, "E")


# Not subject to VAT
@rule("BR-O-01", applies=used("O"))
def br_o_01(c):
    return _exactly_one_breakdown(c, "O", "Not subject to VAT")


@rule("BR-O-08", applies=has_breakdown("O"))
def br_o_08(c):
    return _taxable_check(c, "O", by_rate=False)


@rule("BR-O-09", applies=has_breakdown("O"))
def br_o_09(c):
    return _zero_tax(c, "O")


@rule("BR-O-13", applies=has_breakdown("O"))
def br_o_13(c):
    return [
        f"document allowance {i}: category {_ac_category(c, n)!r} is not allowed with an O breakdown."
        for i, n in enumerate(c.doc_allowances(), 1)
        if _ac_category(c, n) != "O"
    ]


@rule("BR-KSA-11", applies=line_used("O"))
def ksa_11(c):
    return _line_rate_zero(c, "O", if_exists=True)


@rule("BR-KSA-12", applies=ac_used("allowance", "O"))
def ksa_12(c):
    return _ac_rate_check(c, c.doc_allowances(), "O", positive=False, if_exists=True, label="document allowance")


@rule("BR-KSA-13", applies=ac_used("charge", "O"))
def ksa_13(c):
    return _ac_rate_check(c, c.doc_charges(), "O", positive=False, if_exists=True, label="document charge")


def _reason_code_required(c: InvoiceContext, code: str) -> list[str]:
    return [f"{code} breakdown: VAT exemption/exception reason code (BT-121) is missing." for n in _breakdowns(c, code) if not c.text("cac:TaxCategory/cbc:TaxExemptionReasonCode", n)]


@rule("BR-KSA-23", applies=has_breakdown("E"))
def ksa_23(c):
    return _reason_code_required(c, "E")


@rule("BR-KSA-24", applies=has_breakdown("O"))
def ksa_24(c):
    return _reason_code_required(c, "O")


@rule("BR-KSA-69", applies=has_breakdown("Z"))
def ksa_69(c):
    return _reason_code_required(c, "Z")


def any_zeo(c: InvoiceContext) -> bool:
    return any(c.text("cac:TaxCategory/cbc:ID", n) in {"Z", "E", "O"} for n in c.subtotals())


@rule("BR-KSA-CL-04", applies=any_zeo)
def ksa_cl_04(c):
    table = code_lists()["vat_exemption_reason_codes"]["by_category"]
    problems = []
    for node in c.subtotals():
        category = c.text("cac:TaxCategory/cbc:ID", node)
        if category not in {"Z", "E", "O"}:
            continue
        code = c.text("cac:TaxCategory/cbc:TaxExemptionReasonCode", node)
        if code is None:
            problems.append(f"{category} breakdown: reason code (BT-121) is missing.")
        elif code not in table[category]:
            problems.append(f"{category} breakdown: reason code {code!r} is not listed for category {category} in section 11.2.4.")
    return problems


@rule(
    "BR-KSA-83",
    applies=any_zeo,
    coverage=Coverage.PARTIAL,
    note="Checks that the reason text exists. Matching the text to the 11.2.4 wording is not enforced because the standard does not say whether Arabic, English or both are expected, and VATEX-SA-OOS is free text.",
)
def ksa_83(c):
    return [
        f"{c.text('cac:TaxCategory/cbc:ID', n)} breakdown: VAT exemption/exception reason text (BT-120) is missing."
        for n in c.subtotals()
        if c.text("cac:TaxCategory/cbc:ID", n) in {"Z", "E", "O"} and not c.text("cac:TaxCategory/cbc:TaxExemptionReason", n)
    ]


@rule("BR-KSA-18")
def ksa_18(c):
    allowed = set(code_lists()["vat_category_codes"]["values"])
    problems = []
    paths = (
        "cac:AllowanceCharge/cac:TaxCategory/cbc:ID",
        "cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID",
        "cac:InvoiceLine/cac:Item/cac:ClassifiedTaxCategory/cbc:ID",
        "cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID",
    )
    for path in paths:
        for value in c.texts(path):
            if value not in allowed:
                problems.append(f"{path}: VAT category {value!r} is not one of S, Z, E, O.")
    return problems
