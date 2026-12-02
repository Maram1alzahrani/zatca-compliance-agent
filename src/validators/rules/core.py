"""Identity, document type, dates, parties and references.

Rule text and page numbers: kb/catalog/official_rules.json (generated from
ZATCA XML Implementation Standard v1.2, section 13).
"""

from __future__ import annotations

import re
from datetime import date

from src.validators.catalog import code_lists
from src.validators.context import TRANSACTION_PATTERN, InvoiceContext
from src.validators.registry import rule
from src.validators.result import Coverage


SELLER = "cac:AccountingSupplierParty/cac:Party"
BUYER = "cac:AccountingCustomerParty/cac:Party"
VAT_15 = re.compile(r"^3[0-9]{13}3$")
ALNUM = re.compile(r"^[A-Za-z0-9]+$")
TIME_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z?$")


def standard(c: InvoiceContext) -> bool:
    return c.is_standard


def simplified(c: InvoiceContext) -> bool:
    return c.is_simplified


def notes(c: InvoiceContext) -> bool:
    return c.is_note


def _missing(c: InvoiceContext, path: str, label: str) -> list[str]:
    return [] if c.text(path) else [f"{label} is missing or empty ({path})."]


# ---------------------------------------------------------------- BR (EN 16931)
@rule("BR-02")
def br_02(c):
    return _missing(c, "cbc:ID", "Invoice number (BT-1)")


@rule("BR-03")
def br_03(c):
    return _missing(c, "cbc:IssueDate", "Invoice issue date (BT-2)")


@rule("BR-04")
def br_04(c):
    return _missing(c, "cbc:InvoiceTypeCode", "Invoice type code (BT-3)")


@rule("BR-05")
def br_05(c):
    return _missing(c, "cbc:DocumentCurrencyCode", "Invoice currency code (BT-5)")


@rule("BR-06")
def br_06(c):
    return _missing(c, f"{SELLER}/cac:PartyLegalEntity/cbc:RegistrationName", "Seller name (BT-27)")


@rule("BR-08")
def br_08(c):
    return [] if c.exists(f"{SELLER}/cac:PostalAddress") else ["Seller postal address (BG-5) is missing."]


@rule("BR-09", applies=lambda c: c.exists(f"{SELLER}/cac:PostalAddress"))
def br_09(c):
    return _missing(c, f"{SELLER}/cac:PostalAddress/cac:Country/cbc:IdentificationCode", "Seller country code (BT-40)")


@rule("BR-10", applies=standard)
def br_10(c):
    return [] if c.exists(f"{BUYER}/cac:PostalAddress") else ["Buyer postal address (BG-8) is missing."]


@rule("BR-13")
def br_13(c):
    return _missing(c, "cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount", "Invoice total amount without VAT (BT-109)")


@rule("BR-14")
def br_14(c):
    return _missing(c, "cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount", "Invoice total amount with VAT (BT-112)")


@rule("BR-15")
def br_15(c):
    return _missing(c, "cac:LegalMonetaryTotal/cbc:PayableAmount", "Amount due for payment (BT-115)")


@rule("BR-16")
def br_16(c):
    return [] if c.lines() else ["The invoice has no Invoice line (BG-25)."]


def _per_line(c: InvoiceContext, path: str, label: str) -> list[str]:
    return [f"{c.line_name(line)}: {label} is missing." for line in c.lines() if not c.text(path, line)]


@rule("BR-21", applies=lambda c: bool(c.lines()))
def br_21(c):
    return [f"line #{i}: Invoice line identifier (BT-126) is missing." for i, line in enumerate(c.lines(), 1) if not c.text("cbc:ID", line)]


@rule("BR-22", applies=lambda c: bool(c.lines()))
def br_22(c):
    return _per_line(c, "cbc:InvoicedQuantity", "Invoiced quantity (BT-129)")


@rule("BR-24", applies=lambda c: bool(c.lines()))
def br_24(c):
    return _per_line(c, "cbc:LineExtensionAmount", "Invoice line net amount (BT-131)")


@rule("BR-25", applies=lambda c: bool(c.lines()))
def br_25(c):
    return _per_line(c, "cac:Item/cbc:Name", "Item name (BT-153)")


@rule("BR-26", applies=lambda c: bool(c.lines()))
def br_26(c):
    return _per_line(c, "cac:Price/cbc:PriceAmount", "Item net price (BT-146)")


@rule("BR-49", applies=lambda c: c.exists("cac:PaymentMeans"))
def br_49(c):
    return [
        f"PaymentMeans #{i} has no Payment means type code (BT-81)."
        for i, node in enumerate(c.nodes("cac:PaymentMeans"), 1)
        if not c.text("cbc:PaymentMeansCode", node)
    ]


@rule("BR-55", applies=lambda c: c.exists("cac:BillingReference"))
def br_55(c):
    return [
        f"BillingReference #{i} has no Preceding Invoice reference (BT-25)."
        for i, node in enumerate(c.nodes("cac:BillingReference"), 1)
        if not c.text("cac:InvoiceDocumentReference/cbc:ID", node)
    ]


# ---------------------------------------------------------------- BR-KSA identity and type
@rule("BR-KSA-03")
def ksa_03(c):
    value = c.text("cbc:UUID")
    if not value:
        return ["UUID (KSA-1) is missing."]
    if not re.fullmatch(r"[A-Za-z0-9-]+", value):
        return [f"UUID {value!r} contains characters other than letters, digits and dashes."]
    return []


@rule("BR-KSA-04", applies=lambda c: c.exists("cbc:IssueDate"))
def ksa_04(c):
    value = c.text("cbc:IssueDate")
    try:
        issued = date.fromisoformat(value or "")
    except ValueError:
        return []  # format failures are reported by BR-KSA-F-01
    if issued > c.validation_date:
        return [f"Issue date {issued} is after the validation date {c.validation_date}."]
    return []


@rule("BR-KSA-05", applies=lambda c: c.exists("cbc:InvoiceTypeCode"))
def ksa_05(c):
    allowed = code_lists()["invoice_type_codes"]["values"]
    if c.type_code not in allowed:
        return [f"Invoice type code {c.type_code!r} is not one of {sorted(allowed)}."]
    return []


@rule("BR-KSA-06")
def ksa_06(c):
    if not c.transaction_code:
        return ["Invoice transaction code (KSA-2, cbc:InvoiceTypeCode/@name) is missing."]
    if not TRANSACTION_PATTERN.fullmatch(c.transaction_code):
        return [f"Transaction code {c.transaction_code!r} does not match NNPNESB (01|02 followed by five 0/1 flags)."]
    return []


@rule("BR-KSA-07", applies=lambda c: c.export)
def ksa_07(c):
    return ["Export invoice (position 5 = 1) is also flagged self-billed (position 7 = 1)."] if c.self_billed else []


@rule("BR-KSA-31", applies=simplified)
def ksa_31(c):
    problems = []
    if c.export:
        problems.append("Simplified documents cannot be export transactions (position 5 must be 0).")
    if c.self_billed:
        problems.append("Simplified documents cannot be self-billed (position 7 must be 0).")
    return problems


@rule("BR-KSA-15", applies=lambda c: c.type_code == "388" and c.is_standard)
def ksa_15(c):
    return _missing(c, "cac:Delivery/cbc:ActualDeliveryDate", "Supply date (KSA-5)")


@rule("BR-KSA-17", applies=notes)
def ksa_17(c):
    return _missing(c, "cac:PaymentMeans/cbc:InstructionNote", "Reason for issuing the credit/debit note (KSA-10)")


@rule("BR-KSA-56", applies=notes)
def ksa_56(c):
    return _missing(c, "cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID", "Billing reference ID (BT-25)")


@rule("BR-KSA-35", applies=lambda c: c.exists("cac:Delivery/cbc:LatestDeliveryDate"))
def ksa_35(c):
    return _missing(c, "cac:Delivery/cbc:ActualDeliveryDate", "Supply date (KSA-5)")


@rule("BR-KSA-36", applies=lambda c: c.exists("cac:Delivery/cbc:LatestDeliveryDate") and c.exists("cac:Delivery/cbc:ActualDeliveryDate"))
def ksa_36(c):
    try:
        start = date.fromisoformat(c.text("cac:Delivery/cbc:ActualDeliveryDate") or "")
        end = date.fromisoformat(c.text("cac:Delivery/cbc:LatestDeliveryDate") or "")
    except ValueError:
        return []
    return [f"Supply end date {end} is before supply date {start}."] if end < start else []


@rule("BR-KSA-70")
def ksa_70(c):
    value = c.text("cbc:IssueTime")
    if not value:
        return ["Invoice issue time (KSA-25) is missing."]
    if not TIME_PATTERN.fullmatch(value):
        return [f"Issue time {value!r} is not hh:mm:ss (AST) or hh:mm:ssZ (UTC)."]
    return []


@rule("BR-KSA-68")
def ksa_68(c):
    return _missing(c, "cbc:TaxCurrencyCode", "Tax currency code (BT-6)")


# ---------------------------------------------------------------- seller
@rule("BR-KSA-08")
def ksa_08(c):
    ids = c.nodes(f"{SELLER}/cac:PartyIdentification/cbc:ID")
    allowed = code_lists()["seller_id_schemes"]["values"]
    if not ids:
        return ["Seller identification (BT-29) is missing."]
    problems = []
    if len(ids) != 1:
        problems.append(f"Seller identification (BT-29) must exist only once; found {len(ids)}.")
    for node in ids:
        scheme = node.get("schemeID")
        value = (node.text or "").strip()
        if scheme not in allowed:
            problems.append(f"Seller ID scheme {scheme!r} is not one of {sorted(allowed)}.")
        if not ALNUM.fullmatch(value):
            problems.append(f"Seller ID {value!r} must contain only alphanumeric characters.")
    return problems


SELLER_ADDRESS = (
    ("cbc:StreetName", "street name (BT-35)"),
    ("cbc:BuildingNumber", "building number (KSA-17)"),
    ("cbc:PostalZone", "postal code (BT-38)"),
    ("cbc:CityName", "city (BT-37)"),
    ("cbc:CitySubdivisionName", "district (KSA-3)"),
    ("cac:Country/cbc:IdentificationCode", "country code (BT-40)"),
)


@rule("BR-KSA-09")
def ksa_09(c):
    return [f"Seller address {label} is missing." for path, label in SELLER_ADDRESS if not c.text(f"{SELLER}/cac:PostalAddress/{path}")]


@rule("BR-KSA-37", applies=lambda c: c.exists(f"{SELLER}/cac:PostalAddress/cbc:BuildingNumber"))
def ksa_37(c):
    value = c.text(f"{SELLER}/cac:PostalAddress/cbc:BuildingNumber") or ""
    return [] if re.fullmatch(r"[0-9]{4}", value) else [f"Seller building number {value!r} must contain 4 digits."]


@rule("BR-KSA-66", applies=lambda c: c.exists(f"{SELLER}/cac:PostalAddress/cbc:PostalZone"))
def ksa_66(c):
    value = c.text(f"{SELLER}/cac:PostalAddress/cbc:PostalZone") or ""
    return [] if re.fullmatch(r"[0-9]{5}", value) else [f"Seller postal code {value!r} must be 5 digits."]


SELLER_VAT = f"{SELLER}/cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID"
BUYER_VAT = f"{BUYER}/cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID"


@rule("BR-KSA-39")
def ksa_39(c):
    return _missing(c, SELLER_VAT, "Seller VAT registration number (BT-31)")


@rule("BR-KSA-40", applies=lambda c: c.exists(SELLER_VAT))
def ksa_40(c):
    value = c.text(SELLER_VAT) or ""
    return [] if VAT_15.fullmatch(value) else [f"Seller VAT number {value!r} must be 15 digits starting and ending with 3."]


# ---------------------------------------------------------------- buyer
BUYER_SA_ADDRESS = (
    ("cbc:StreetName", "street name (BT-50)"),
    ("cbc:BuildingNumber", "building number (KSA-18)"),
    ("cbc:PostalZone", "postal code (BT-53)"),
    ("cbc:CityName", "city (BT-52)"),
    ("cbc:CitySubdivisionName", "district (KSA-4)"),
    ("cac:Country/cbc:IdentificationCode", "country code (BT-55)"),
)


@rule("BR-KSA-10", applies=standard)
def ksa_10(c):
    base = f"{BUYER}/cac:PostalAddress"
    required = (("cbc:StreetName", "street (BT-50)"), ("cbc:CityName", "city (BT-52)"), ("cac:Country/cbc:IdentificationCode", "country code (BT-55)"))
    return [f"Buyer address {label} is missing." for path, label in required if not c.text(f"{base}/{path}")]


def buyer_country_sa(c: InvoiceContext) -> bool:
    return c.text(f"{BUYER}/cac:PostalAddress/cac:Country/cbc:IdentificationCode") == "SA"


@rule("BR-KSA-63", applies=buyer_country_sa)
def ksa_63(c):
    return [f"Buyer address {label} is missing (buyer country is SA)." for path, label in BUYER_SA_ADDRESS if not c.text(f"{BUYER}/cac:PostalAddress/{path}")]


@rule("BR-KSA-67", applies=buyer_country_sa)
def ksa_67(c):
    value = c.text(f"{BUYER}/cac:PostalAddress/cbc:PostalZone")
    if value is None:
        return []  # presence is BR-KSA-63
    return [] if re.fullmatch(r"[0-9]{5}", value) else [f"Buyer postal code {value!r} must be 5 digits."]


@rule("BR-KSA-42", applies=standard)
def ksa_42(c):
    return _missing(c, f"{BUYER}/cac:PartyLegalEntity/cbc:RegistrationName", "Buyer name (BT-44)")


@rule("BR-KSA-71", applies=lambda c: c.is_simplified and c.summary)
def ksa_71(c):
    return _missing(c, f"{BUYER}/cac:PartyLegalEntity/cbc:RegistrationName", "Buyer name (BT-44)")


@rule("BR-KSA-72", applies=lambda c: c.is_simplified and c.summary)
def ksa_72(c):
    return _missing(c, "cac:Delivery/cbc:ActualDeliveryDate", "Supply date (KSA-5)") + _missing(
        c, "cac:Delivery/cbc:LatestDeliveryDate", "Supply end date (KSA-24)"
    )


EDU_HEA = {"VATEX-SA-EDU", "VATEX-SA-HEA"}


@rule("BR-KSA-25", applies=lambda c: c.is_simplified and bool(c.exemption_codes() & EDU_HEA))
def ksa_25(c):
    return _missing(c, f"{BUYER}/cac:PartyLegalEntity/cbc:RegistrationName", "Buyer name (BT-44)")


@rule("BR-KSA-49", applies=lambda c: bool(c.exemption_codes() & EDU_HEA))
def ksa_49(c):
    ids = c.nodes(f"{BUYER}/cac:PartyIdentification/cbc:ID[@schemeID='NAT']")
    return [] if any((node.text or "").strip() for node in ids) else ["Other buyer ID (BT-46) with schemeID NAT is required for VATEX-SA-EDU/HEA."]


@rule("BR-KSA-14", applies=lambda c: c.exists(f"{BUYER}/cac:PartyIdentification/cbc:ID"))
def ksa_14(c):
    allowed = code_lists()["buyer_id_schemes"]["values"]
    problems = []
    for node in c.nodes(f"{BUYER}/cac:PartyIdentification/cbc:ID"):
        scheme = node.get("schemeID")
        value = (node.text or "").strip()
        if scheme not in allowed:
            problems.append(f"Buyer ID scheme {scheme!r} is not one of {sorted(allowed)}.")
        if not ALNUM.fullmatch(value):
            problems.append(f"Buyer ID {value!r} must contain only alphanumeric characters.")
    return problems


@rule("BR-KSA-81", applies=lambda c: c.is_standard and not c.text(BUYER_VAT))
def ksa_81(c):
    return _missing(c, f"{BUYER}/cac:PartyIdentification/cbc:ID", "Other buyer ID (BT-46), required when buyer VAT (BT-48) is absent,")


@rule("BR-KSA-44", applies=lambda c: c.exists(BUYER_VAT) and not c.export)
def ksa_44(c):
    value = c.text(BUYER_VAT) or ""
    return [] if VAT_15.fullmatch(value) else [f"Buyer VAT number {value!r} must be 15 digits starting and ending with 3."]


@rule("BR-KSA-46", applies=lambda c: c.export)
def ksa_46(c):
    return ["Buyer VAT number (BT-48) must not exist in an export invoice."] if c.exists(BUYER_VAT) else []


__all__ = ["Coverage"]
