"""Rule-targeted mutations: each breaks one official rule on a valid scenario.

A mutation records the rule it targets (`target`). Other rules may fail as
legitimate consequences (for example removing a line amount also breaks the
totals); evaluation therefore scores recall on the target and reports any
additional failures separately.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Callable

from lxml import etree

from src.datasets import scenarios as S
from src.datasets.builder import build_invoice
from src.security.xades import NSX as NS


Op = Callable[[etree._Element], None]


@dataclass(frozen=True)
class Mutation:
    mutation_id: str
    target: str
    scenario: str
    description: str
    apply: Op


def _nodes(root, path):
    found = root.xpath(path, namespaces=NS)
    if not found:
        raise LookupError(f"mutation path not found: {path}")
    return found


def remove(path: str) -> Op:
    def op(root):
        for node in _nodes(root, path):
            node.getparent().remove(node)
    return op


def set_text(path: str, value: str) -> Op:
    def op(root):
        for node in _nodes(root, path):
            node.text = value
    return op


def set_attr(path: str, name: str, value: str) -> Op:
    def op(root):
        for node in _nodes(root, path):
            node.set(name, value)
    return op


def add_after(path: str, tag: str, text: str | None = None, **attrs) -> Op:
    def op(root):
        anchor = _nodes(root, path)[0]
        prefix, local = tag.split(":")
        node = etree.Element(f"{{{NS[prefix]}}}{local}", **attrs)
        node.text = text
        anchor.addnext(node)
    return op


def duplicate(path: str) -> Op:
    def op(root):
        node = _nodes(root, path)[0]
        node.addnext(copy.deepcopy(node))
    return op


def insert_xml(after_path: str, fragment: str) -> Op:
    """Insert a cac/cbc fragment immediately after the first node at after_path."""
    def op(root):
        wrapper = etree.fromstring(
            f'<w xmlns:cac="{NS["cac"]}" xmlns:cbc="{NS["cbc"]}">{fragment}</w>'
        )
        anchor = _nodes(root, after_path)[0]
        for child in reversed(list(wrapper)):
            anchor.addnext(child)
    return op


def ac_xml(charge: bool, amount: str, category: str, rate: str, extra: str = "") -> str:
    reason = "<cbc:AllowanceChargeReasonCode>FC</cbc:AllowanceChargeReasonCode>" if charge else ""
    return (
        f"<cac:AllowanceCharge><cbc:ChargeIndicator>{'true' if charge else 'false'}</cbc:ChargeIndicator>{reason}"
        f"<cbc:AllowanceChargeReason>Test</cbc:AllowanceChargeReason>{extra}<cbc:Amount currencyID=\"SAR\">{amount}</cbc:Amount>"
        f"<cac:TaxCategory><cbc:ID>{category}</cbc:ID><cbc:Percent>{rate}</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:AllowanceCharge>"
    )


def chain(*ops: Op) -> Op:
    def op(root):
        for item in ops:
            item(root)
    return op


SELLER = "cac:AccountingSupplierParty/cac:Party"
BUYER = "cac:AccountingCustomerParty/cac:Party"
SADDR = f"{SELLER}/cac:PostalAddress"
BADDR = f"{BUYER}/cac:PostalAddress"
LMT = "cac:LegalMonetaryTotal"
SUB = "cac:TaxTotal[cac:TaxSubtotal]/cac:TaxSubtotal"
L1 = "cac:InvoiceLine[1]"
XSIG = "ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/sig:UBLDocumentSignatures/sac:SignatureInformation/ds:Signature"
QR_VALUE = "cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject"


def M(mid, target, scenario, description, op):
    return Mutation(mid, target, scenario, description, op)


MUTATIONS: list[Mutation] = [
    # identity, type, dates
    M("rm-id", "BR-02", "standard_invoice", "Remove invoice number", remove("cbc:ID")),
    M("rm-issue-date", "BR-03", "standard_invoice", "Remove issue date", remove("cbc:IssueDate")),
    M("rm-type", "BR-04", "standard_invoice", "Remove invoice type code", remove("cbc:InvoiceTypeCode")),
    M("rm-currency", "BR-05", "standard_invoice", "Remove document currency", remove("cbc:DocumentCurrencyCode")),
    M("bad-uuid", "BR-KSA-03", "standard_invoice", "UUID with invalid characters", set_text("cbc:UUID", "abc_123!")),
    M("future-date", "BR-KSA-04", "standard_invoice", "Issue date after validation date", chain(set_text("cbc:IssueDate", "2027-01-05"), set_text("cac:Delivery/cbc:ActualDeliveryDate", "2027-01-05"))),
    M("bad-type", "BR-KSA-05", "standard_invoice", "Invoice type code 380", set_text("cbc:InvoiceTypeCode", "380")),
    M("bad-transaction", "BR-KSA-06", "standard_invoice", "Transaction code 03XXXXX", set_attr("cbc:InvoiceTypeCode", "name", "0300000")),
    M("export-selfbilled", "BR-KSA-07", "export_zero_rated", "Export flagged self-billed", set_attr("cbc:InvoiceTypeCode", "name", "0100101")),
    M("simplified-export", "BR-KSA-31", "simplified_invoice", "Simplified export flag", set_attr("cbc:InvoiceTypeCode", "name", "0200100")),
    M("rm-supply-date", "BR-KSA-15", "standard_invoice", "Remove supply date", remove("cac:Delivery")),
    M("note-no-reason", "BR-KSA-17", "standard_credit_note", "Credit note without reason", remove("cac:PaymentMeans/cbc:InstructionNote")),
    M("note-no-billing-ref", "BR-KSA-56", "standard_credit_note", "Credit note without billing reference", remove("cac:BillingReference")),
    M("billing-ref-empty", "BR-55", "standard_credit_note", "Billing reference without ID", remove("cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID")),
    M("end-without-start", "BR-KSA-35", "simplified_summary", "Supply end date without supply date", remove("cac:Delivery/cbc:ActualDeliveryDate")),
    M("end-before-start", "BR-KSA-36", "simplified_summary", "Supply end date before start", set_text("cac:Delivery/cbc:LatestDeliveryDate", "2026-10-01")),
    M("rm-time", "BR-KSA-70", "standard_invoice", "Remove issue time", remove("cbc:IssueTime")),
    M("bad-time", "BR-KSA-70", "standard_invoice", "Issue time 25:00", set_text("cbc:IssueTime", "25:61:00")),
    M("rm-tax-currency", "BR-KSA-68", "standard_invoice", "Remove tax currency", remove("cbc:TaxCurrencyCode")),
    M("bad-date-format", "BR-KSA-F-01", "standard_invoice", "Issue date as DD/MM/YYYY", set_text("cbc:IssueDate", "20/11/2026")),
    M("bad-profile", "BR-KSA-EN16931-01", "standard_invoice", "ProfileID not reporting:1.0", set_text("cbc:ProfileID", "clearance:1.0")),
    M("tax-currency-usd", "BR-KSA-EN16931-02", "foreign_currency", "Tax currency USD", set_text("cbc:TaxCurrencyCode", "USD")),
    # seller
    M("rm-seller-name", "BR-06", "standard_invoice", "Remove seller name", remove(f"{SELLER}/cac:PartyLegalEntity")),
    M("rm-seller-address", "BR-08", "standard_invoice", "Remove seller address", remove(SADDR)),
    M("rm-seller-country", "BR-09", "standard_invoice", "Remove seller country", remove(f"{SADDR}/cac:Country")),
    M("rm-seller-district", "BR-KSA-09", "standard_invoice", "Remove seller district", remove(f"{SADDR}/cbc:CitySubdivisionName")),
    M("seller-building-3", "BR-KSA-37", "standard_invoice", "Seller building number 123", set_text(f"{SADDR}/cbc:BuildingNumber", "123")),
    M("seller-postal-4", "BR-KSA-66", "standard_invoice", "Seller postal code 1234", set_text(f"{SADDR}/cbc:PostalZone", "1234")),
    M("rm-seller-vat", "BR-KSA-39", "standard_invoice", "Remove seller VAT", remove(f"{SELLER}/cac:PartyTaxScheme")),
    M("bad-seller-vat", "BR-KSA-40", "standard_invoice", "Seller VAT starting with 1", set_text(f"{SELLER}/cac:PartyTaxScheme/cbc:CompanyID", "110123456700003")),
    M("seller-id-scheme", "BR-KSA-08", "standard_invoice", "Seller ID scheme NAT", set_attr(f"{SELLER}/cac:PartyIdentification/cbc:ID", "schemeID", "NAT")),
    M("seller-id-twice", "BR-KSA-08", "standard_invoice", "Seller ID twice", duplicate(f"{SELLER}/cac:PartyIdentification")),
    # buyer
    M("rm-buyer-address", "BR-10", "standard_invoice", "Remove buyer address", remove(BADDR)),
    M("rm-buyer-street", "BR-KSA-10", "standard_invoice", "Remove buyer street", remove(f"{BADDR}/cbc:StreetName")),
    M("rm-buyer-building", "BR-KSA-63", "standard_invoice", "Remove Saudi buyer building number", remove(f"{BADDR}/cbc:BuildingNumber")),
    M("buyer-postal-3", "BR-KSA-67", "standard_invoice", "Saudi buyer postal code 123", set_text(f"{BADDR}/cbc:PostalZone", "123")),
    M("rm-buyer-name", "BR-KSA-42", "standard_invoice", "Remove buyer name", remove(f"{BUYER}/cac:PartyLegalEntity")),
    M("summary-no-buyer-name", "BR-KSA-71", "simplified_summary", "Summary invoice without buyer name", chain(remove(f"{BUYER}/cac:PartyLegalEntity"), add_after(f"{BUYER}", "cac:PartyName"), )),
    M("summary-no-end", "BR-KSA-72", "simplified_summary", "Summary invoice without end date", remove("cac:Delivery/cbc:LatestDeliveryDate")),
    M("bad-buyer-vat", "BR-KSA-44", "standard_invoice", "Buyer VAT 14 digits", set_text(f"{BUYER}/cac:PartyTaxScheme/cbc:CompanyID", "31111111110003")),
    M("export-with-buyer-vat", "BR-KSA-46", "export_zero_rated", "Export with buyer VAT", insert_xml(BADDR, "<cac:PartyTaxScheme><cbc:CompanyID>300000000000003</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>")),
    M("buyer-id-scheme", "BR-KSA-14", "export_zero_rated", "Buyer ID scheme XYZ", set_attr(f"{BUYER}/cac:PartyIdentification/cbc:ID", "schemeID", "XYZ")),
    M("no-buyer-vat-no-id", "BR-KSA-81", "standard_invoice", "Buyer without VAT or other ID", remove(f"{BUYER}/cac:PartyTaxScheme")),
    # lines
    M("rm-lines", "BR-16", "standard_invoice", "Remove all invoice lines", remove("cac:InvoiceLine")),
    M("rm-line-id", "BR-21", "standard_invoice", "Remove line ID", remove(f"{L1}/cbc:ID")),
    M("rm-line-qty", "BR-22", "standard_invoice", "Remove line quantity", remove(f"{L1}/cbc:InvoicedQuantity")),
    M("rm-line-net", "BR-24", "standard_invoice", "Remove line net amount", remove(f"{L1}/cbc:LineExtensionAmount")),
    M("rm-item-name", "BR-25", "standard_invoice", "Remove item name", remove(f"{L1}/cac:Item/cbc:Name")),
    M("rm-price", "BR-26", "standard_invoice", "Remove item price", remove(f"{L1}/cac:Price/cbc:PriceAmount")),
    M("rm-line-category", "BR-CO-04", "standard_invoice", "Remove line VAT category", remove(f"{L1}/cac:Item/cac:ClassifiedTaxCategory/cbc:ID")),
    M("wrong-line-net", "BR-KSA-EN16931-11", "standard_invoice", "Line net off by 10", set_text(f"{L1}/cbc:LineExtensionAmount", "1.00")),
    M("zero-base-qty", "BR-KSA-EN16931-12", "standard_invoice", "Base quantity 0", chain(add_after(f"{L1}/cac:Price/cbc:PriceAmount", "cbc:BaseQuantity", "0", unitCode="PCE"))),
    M("wrong-line-total", "BR-KSA-51", "standard_invoice", "Line amount with VAT off", set_text(f"{L1}/cac:TaxTotal/cbc:RoundingAmount", "1.00")),
    M("rm-line-vat", "BR-KSA-52", "standard_invoice", "Remove line VAT amount", remove(f"{L1}/cac:TaxTotal/cbc:TaxAmount")),
    M("rm-line-rounding", "BR-KSA-53", "standard_invoice", "Remove line amount with VAT", remove(f"{L1}/cac:TaxTotal/cbc:RoundingAmount")),
    M("negative-qty", "BR-KSA-F-04", "standard_invoice", "Negative quantity", set_text(f"{L1}/cbc:InvoicedQuantity", "-2")),
    M("three-decimals-line", "BR-DEC-23", "standard_invoice", "Line net with 3 decimals", set_text(f"{L1}/cbc:LineExtensionAmount", "300.000")),
    M("three-decimals-line-vat", "BR-KSA-DEC-03", "standard_invoice", "Line VAT with 3 decimals", set_text(f"{L1}/cac:TaxTotal/cbc:TaxAmount", "45.000")),
    M("three-decimals-line-total", "BR-KSA-DEC-04", "standard_invoice", "Line total with 3 decimals", set_text(f"{L1}/cac:TaxTotal/cbc:RoundingAmount", "345.000")),
    M("rate-with-percent", "BR-KSA-DEC-02", "standard_invoice", "VAT rate 150", set_text(f"{L1}/cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", "150.00")),
    # totals
    M("wrong-bt106", "BR-CO-10", "standard_invoice", "BT-106 off", set_text(f"{LMT}/cbc:LineExtensionAmount", "1.00")),
    M("wrong-bt109", "BR-CO-13", "standard_invoice", "BT-109 off", set_text(f"{LMT}/cbc:TaxExclusiveAmount", "1.00")),
    M("wrong-bt110", "BR-CO-14", "standard_invoice", "BT-110 off", set_text("cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount", "1.00")),
    M("wrong-bt112", "BR-CO-15", "standard_invoice", "BT-112 off", set_text(f"{LMT}/cbc:TaxInclusiveAmount", "1.00")),
    M("wrong-bt115", "BR-CO-16", "standard_invoice", "BT-115 off", set_text(f"{LMT}/cbc:PayableAmount", "1.00")),
    M("wrong-bt117", "BR-CO-17", "standard_invoice", "BT-117 off", set_text(f"{SUB}/cbc:TaxAmount", "1.00")),
    M("rm-breakdown", "BR-CO-18", "standard_invoice", "Remove VAT breakdown", remove(SUB)),
    M("rm-bt109", "BR-13", "standard_invoice", "Remove BT-109", remove(f"{LMT}/cbc:TaxExclusiveAmount")),
    M("rm-bt112", "BR-14", "standard_invoice", "Remove BT-112", remove(f"{LMT}/cbc:TaxInclusiveAmount")),
    M("rm-bt115", "BR-15", "standard_invoice", "Remove BT-115", remove(f"{LMT}/cbc:PayableAmount")),
    M("rm-bt116", "BR-45", "standard_invoice", "Remove BT-116", remove(f"{SUB}/cbc:TaxableAmount")),
    M("rm-bt117", "BR-46", "standard_invoice", "Remove BT-117", remove(f"{SUB}/cbc:TaxAmount")),
    M("rm-bt118", "BR-47", "standard_invoice", "Remove BT-118", remove(f"{SUB}/cac:TaxCategory/cbc:ID")),
    M("rm-bt119", "BR-48", "standard_invoice", "Remove BT-119", remove(f"{SUB}/cac:TaxCategory/cbc:Percent")),
    M("bt110-3dp", "BR-DEC-13", "standard_invoice", "BT-110 with 3 decimals", set_text("cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount", "9.999")),
    M("bt115-3dp", "BR-DEC-18", "standard_invoice", "BT-115 with 3 decimals", set_text(f"{LMT}/cbc:PayableAmount", "9.999")),
    M("bt109-3dp", "BR-DEC-12", "standard_invoice", "BT-109 with 3 decimals", set_text(f"{LMT}/cbc:TaxExclusiveAmount", "9.999")),
    M("bt112-3dp", "BR-DEC-14", "standard_invoice", "BT-112 with 3 decimals", set_text(f"{LMT}/cbc:TaxInclusiveAmount", "9.999")),
    M("bt106-3dp", "BR-DEC-09", "standard_invoice", "BT-106 with 3 decimals", set_text(f"{LMT}/cbc:LineExtensionAmount", "9.999")),
    M("bt107-3dp", "BR-DEC-10", "standard_invoice", "BT-107 with 3 decimals", set_text(f"{LMT}/cbc:AllowanceTotalAmount", "0.001")),
    M("bt113-3dp", "BR-DEC-16", "standard_invoice", "BT-113 with 3 decimals", set_text(f"{LMT}/cbc:PrepaidAmount", "0.001")),
    M("bt116-3dp", "BR-DEC-19", "standard_invoice", "BT-116 with 3 decimals", set_text(f"{SUB}/cbc:TaxableAmount", "9.999")),
    M("bt117-3dp", "BR-DEC-20", "standard_invoice", "BT-117 with 3 decimals", set_text(f"{SUB}/cbc:TaxAmount", "9.999")),
    M("bt111-3dp", "BR-DEC-15", "standard_invoice", "BT-111 with 3 decimals", set_text("cac:TaxTotal[not(cac:TaxSubtotal)]/cbc:TaxAmount", "9.999")),
    M("two-taxtotals-with-sub", "BR-KSA-EN16931-08", "standard_invoice", "Duplicate TaxTotal with subtotal", duplicate("cac:TaxTotal[cac:TaxSubtotal]")),
    M("no-taxtotal-sar", "BR-KSA-EN16931-09", "standard_invoice", "Remove TaxTotal without subtotal", remove("cac:TaxTotal[not(cac:TaxSubtotal)]")),
    M("bt111-wrong-currency", "BR-53", "foreign_currency", "BT-111 in USD", set_attr("cac:TaxTotal[not(cac:TaxSubtotal)]/cbc:TaxAmount", "currencyID", "USD")),
    # code lists
    M("bad-currency-attr", "BR-CL-03", "standard_invoice", "currencyID QQQ", set_attr(f"{LMT}/cbc:PayableAmount", "currencyID", "QQQ")),
    M("bad-currency-attr-ksa", "BR-KSA-CL-01", "standard_invoice", "currencyID ABC", set_attr(f"{L1}/cbc:LineExtensionAmount", "currencyID", "ABC")),
    M("bad-doc-currency", "BR-CL-04", "standard_invoice", "Document currency RIY", set_text("cbc:DocumentCurrencyCode", "RIY")),
    M("bad-tax-currency", "BR-CL-05", "standard_invoice", "Tax currency RIY", set_text("cbc:TaxCurrencyCode", "RIY")),
    M("bad-country", "BR-CL-14", "standard_invoice", "Country code KSA", set_text(f"{SADDR}/cac:Country/cbc:IdentificationCode", "KSA")),
    M("mixed-currency", "BR-KSA-CL-02", "standard_invoice", "Line amount in USD", set_attr(f"{L1}/cbc:LineExtensionAmount", "currencyID", "USD")),
    M("bad-mime", "BR-KSA-CL-03", "standard_invoice", "PIH mimeCode invalid", set_attr("cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject", "mimeCode", "plain text")),
    M("bad-category", "BR-KSA-18", "standard_invoice", "Line VAT category AE", set_text(f"{L1}/cac:Item/cac:ClassifiedTaxCategory/cbc:ID", "AE")),
    # VAT categories
    M("wrong-s-taxable", "BR-S-08", "standard_invoice", "S taxable amount off", set_text(f"{SUB}/cbc:TaxableAmount", "1.00")),
    M("wrong-s-tax", "BR-S-09", "standard_invoice", "S tax amount off", set_text(f"{SUB}/cbc:TaxAmount", "2.00")),
    M("s-with-exemption", "BR-S-10", "standard_invoice", "S breakdown with exemption code", add_after(f"{SUB}/cac:TaxCategory/cbc:Percent", "cbc:TaxExemptionReasonCode", "VATEX-SA-29")),
    M("z-rate", "BR-Z-05", "export_zero_rated", "Zero-rated line at 5%", set_text(f"{L1}/cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", "5.00")),
    M("z-no-breakdown", "BR-Z-01", "export_zero_rated", "Zero-rated breakdown removed", remove(SUB)),
    M("z-taxable", "BR-Z-08", "export_zero_rated", "Z taxable off", set_text(f"{SUB}/cbc:TaxableAmount", "1.00")),
    M("z-tax", "BR-Z-09", "export_zero_rated", "Z tax not zero", set_text(f"{SUB}/cbc:TaxAmount", "3.00")),
    M("z-no-reason", "BR-KSA-69", "export_zero_rated", "Z without reason code", remove(f"{SUB}/cac:TaxCategory/cbc:TaxExemptionReasonCode")),
    M("z-wrong-reason", "BR-KSA-CL-04", "export_zero_rated", "Z with E reason code", set_text(f"{SUB}/cac:TaxCategory/cbc:TaxExemptionReasonCode", "VATEX-SA-30")),
    M("z-no-reason-text", "BR-KSA-83", "export_zero_rated", "Z without reason text", remove(f"{SUB}/cac:TaxCategory/cbc:TaxExemptionReason")),
    M("e-rate", "BR-E-05", "mixed_categories", "Exempt line at 15%", set_text("cac:InvoiceLine[2]/cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", "15.00")),
    M("e-no-breakdown", "BR-E-01", "mixed_categories", "Exempt breakdown removed", remove(f"{SUB}[cac:TaxCategory/cbc:ID='E']")),
    M("e-taxable", "BR-E-08", "mixed_categories", "E taxable off", set_text(f"{SUB}[cac:TaxCategory/cbc:ID='E']/cbc:TaxableAmount", "1.00")),
    M("e-tax", "BR-E-09", "mixed_categories", "E tax not zero", set_text(f"{SUB}[cac:TaxCategory/cbc:ID='E']/cbc:TaxAmount", "4.00")),
    M("e-no-reason", "BR-KSA-23", "mixed_categories", "E without reason code", remove(f"{SUB}[cac:TaxCategory/cbc:ID='E']/cac:TaxCategory/cbc:TaxExemptionReasonCode")),
    M("o-no-breakdown", "BR-O-01", "mixed_categories", "O breakdown removed", remove(f"{SUB}[cac:TaxCategory/cbc:ID='O']")),
    M("o-taxable", "BR-O-08", "mixed_categories", "O taxable off", set_text(f"{SUB}[cac:TaxCategory/cbc:ID='O']/cbc:TaxableAmount", "1.00")),
    M("o-tax", "BR-O-09", "mixed_categories", "O tax not zero", set_text(f"{SUB}[cac:TaxCategory/cbc:ID='O']/cbc:TaxAmount", "5.00")),
    M("o-no-reason", "BR-KSA-24", "mixed_categories", "O without reason code", remove(f"{SUB}[cac:TaxCategory/cbc:ID='O']/cac:TaxCategory/cbc:TaxExemptionReasonCode")),
    M("o-rate", "BR-KSA-11", "mixed_categories", "O line at 15%", set_text("cac:InvoiceLine[3]/cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", "15.00")),
    # allowances / charges
    M("rm-allowance-amount", "BR-31", "with_document_allowance_and_charge", "Allowance without amount", remove("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount")),
    M("rm-allowance-category", "BR-32", "with_document_allowance_and_charge", "Allowance without category", remove("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cac:TaxCategory/cbc:ID")),
    M("rm-charge-amount", "BR-36", "with_document_allowance_and_charge", "Charge without amount", remove("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:Amount")),
    M("rm-charge-category", "BR-37", "with_document_allowance_and_charge", "Charge without category", remove("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cac:TaxCategory/cbc:ID")),
    M("wrong-bt107", "BR-CO-11", "with_document_allowance_and_charge", "BT-107 off", set_text(f"{LMT}/cbc:AllowanceTotalAmount", "1.00")),
    M("wrong-bt108", "BR-CO-12", "with_document_allowance_and_charge", "BT-108 off", set_text(f"{LMT}/cbc:ChargeTotalAmount", "1.00")),
    M("allowance-s-zero-rate", "BR-S-06", "with_document_allowance_and_charge", "S allowance at 0%", set_text("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cac:TaxCategory/cbc:Percent", "0.00")),
    M("charge-s-zero-rate", "BR-S-07", "with_document_allowance_and_charge", "S charge at 0%", set_text("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cac:TaxCategory/cbc:Percent", "0.00")),
    M("charge-no-reason-code", "BR-KSA-19", "with_document_allowance_and_charge", "Charge without reason code", remove("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:AllowanceChargeReasonCode")),
    M("charge-no-reason", "BR-KSA-21", "with_document_allowance_and_charge", "Charge without reason", remove("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:AllowanceChargeReason")),
    M("bad-indicator", "BR-KSA-F-02", "with_document_allowance_and_charge", "ChargeIndicator TRUE", set_text("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:ChargeIndicator", "yes")),
    M("allowance-3dp", "BR-DEC-01", "with_document_allowance_and_charge", "Allowance with 3 decimals", set_text("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount", "50.001")),
    M("charge-3dp", "BR-DEC-05", "with_document_allowance_and_charge", "Charge with 3 decimals", set_text("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:Amount", "30.001")),
    M("bt108-3dp", "BR-DEC-11", "with_document_allowance_and_charge", "BT-108 with 3 decimals", set_text(f"{LMT}/cbc:ChargeTotalAmount", "30.001")),
    M("pct-without-base", "BR-KSA-EN16931-04", "with_document_allowance_and_charge", "Allowance percentage without base", add_after("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:AllowanceChargeReason", "cbc:MultiplierFactorNumeric", "10")),
    M("base-without-pct", "BR-KSA-EN16931-05", "with_document_allowance_and_charge", "Allowance base without percentage", add_after("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount", "cbc:BaseAmount", "500.00", currencyID="SAR")),
    M("pct-mismatch", "BR-KSA-EN16931-03", "with_document_allowance_and_charge", "Allowance amount != base x pct", chain(add_after("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:AllowanceChargeReason", "cbc:MultiplierFactorNumeric", "20"), add_after("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount", "cbc:BaseAmount", "500.00", currencyID="SAR"))),
    M("pct-over-100", "BR-KSA-DEC-01", "with_document_allowance_and_charge", "Allowance percentage 120", chain(add_after("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:AllowanceChargeReason", "cbc:MultiplierFactorNumeric", "120"))),
    # security artefacts
    M("rm-icv", "BR-KSA-33", "standard_invoice", "Remove invoice counter", remove("cac:AdditionalDocumentReference[cbc:ID='ICV']")),
    M("bad-icv", "BR-KSA-34", "standard_invoice", "Invoice counter not numeric", set_text("cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID", "A12")),
    M("rm-pih", "BR-KSA-61", "standard_invoice", "Remove previous invoice hash", remove("cac:AdditionalDocumentReference[cbc:ID='PIH']")),
    M("bad-pih", "BR-KSA-26", "standard_invoice", "PIH not a SHA-256", set_text("cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject", "aGVsbG8=")),
    M("rm-qr", "BR-KSA-27", "standard_invoice", "Remove QR", remove("cac:AdditionalDocumentReference[cbc:ID='QR']")),
    M("rm-stamp", "BR-KSA-60", "simplified_invoice", "Remove cryptographic stamp", remove("ext:UBLExtensions")),
    M("bad-sig-info", "BR-KSA-28", "simplified_invoice", "Wrong SignatureInformation ID", set_text("ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/sig:UBLDocumentSignatures/sac:SignatureInformation/cbc:ID", "urn:wrong")),
    M("bad-sig-ref", "BR-KSA-29", "simplified_invoice", "Wrong cac:Signature ID", set_text("cac:Signature/cbc:ID", "urn:wrong")),
    M("bad-sig-method", "BR-KSA-30", "simplified_invoice", "Wrong signature method", set_text("cac:Signature/cbc:SignatureMethod", "urn:wrong")),
    # formats
    M("empty-element", "BR-KSA-F-03", "standard_invoice", "Empty cbc:Note", add_after("cbc:InvoiceTypeCode", "cbc:Note")),
    M("long-invoice-number", "BR-KSA-F-06", "standard_invoice", "Invoice number of 200 characters", set_text("cbc:ID", "X" * 200)),
    # prepayment
    M("prepaid-no-line", "BR-KSA-73", "final_invoice_with_prepayment", "Prepayment line reference removed", remove("cac:InvoiceLine/cac:DocumentReference")),
    M("prepaid-wrong-type", "BR-KSA-74", "final_invoice_with_prepayment", "Prepayment document type 388", set_text("cac:InvoiceLine/cac:DocumentReference/cbc:DocumentTypeCode", "388")),
    M("prepaid-no-subtotal", "BR-KSA-75", "final_invoice_with_prepayment", "Prepayment subtotal removed", remove("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal")),
    M("prepaid-wrong-tax", "BR-KSA-79", "final_invoice_with_prepayment", "Prepayment VAT off", set_text("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount", "1.00")),
    M("prepaid-wrong-total", "BR-KSA-80", "final_invoice_with_prepayment", "Prepaid amount off", set_text(f"{LMT}/cbc:PrepaidAmount", "999.00")),
    M("prepaid-line-nonzero", "BR-KSA-82", "final_invoice_with_prepayment", "Prepayment line price not zero", set_text("cac:InvoiceLine[cac:DocumentReference]/cac:Price/cbc:PriceAmount", "5.00")),
    M("prepaid-bad-time", "BR-KSA-F-05", "final_invoice_with_prepayment", "Prepayment issue time 10.15", set_text("cac:InvoiceLine/cac:DocumentReference/cbc:IssueTime", "10.15")),
    # coverage of remaining rules
    M("pm-no-code", "BR-49", "standard_invoice", "PaymentMeans without code", remove("cac:PaymentMeans/cbc:PaymentMeansCode")),
    M("line-allowance-no-amount", "BR-41", "line_allowance_charge", "Line allowance without amount", remove("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount")),
    M("line-charge-no-amount", "BR-43", "line_allowance_charge", "Line charge without amount", remove("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:Amount")),
    M("line-charge-no-code", "BR-KSA-20", "line_allowance_charge", "Line charge without reason code", remove("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:AllowanceChargeReasonCode")),
    M("line-charge-no-reason", "BR-KSA-22", "line_allowance_charge", "Line charge without reason", remove("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:AllowanceChargeReason")),
    M("line-allowance-3dp", "BR-DEC-24", "line_allowance_charge", "Line allowance 3 decimals", set_text("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount", "100.001")),
    M("line-charge-3dp", "BR-DEC-27", "line_allowance_charge", "Line charge 3 decimals", set_text("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:Amount", "25.001")),
    M("line-allowance-base-3dp", "BR-DEC-25", "line_allowance_charge", "Line allowance base 3 decimals", add_after("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount", "cbc:BaseAmount", "1000.001", currencyID="SAR")),
    M("line-charge-base-3dp", "BR-DEC-28", "line_allowance_charge", "Line charge base 3 decimals", add_after("cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:Amount", "cbc:BaseAmount", "250.001", currencyID="SAR")),
    M("doc-allowance-base-3dp", "BR-DEC-02", "with_document_allowance_and_charge", "Document allowance base 3 decimals", add_after("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:Amount", "cbc:BaseAmount", "500.001", currencyID="SAR")),
    M("doc-charge-base-3dp", "BR-DEC-06", "with_document_allowance_and_charge", "Document charge base 3 decimals", add_after("cac:AllowanceCharge[cbc:ChargeIndicator='true']/cbc:Amount", "cbc:BaseAmount", "300.001", currencyID="SAR")),
    M("rounding-3dp", "BR-DEC-17", "standard_invoice", "Rounding amount 3 decimals", add_after(f"{LMT}/cbc:PrepaidAmount", "cbc:PayableRoundingAmount", "0.001", currencyID="SAR")),
    M("prepaid-subtotal-3dp", "BR-KSA-DEC-06", "final_invoice_with_prepayment", "Prepayment taxable 3 decimals", set_text("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount", "1000.001")),
    M("prepaid-z-rate", "BR-KSA-76", "final_invoice_with_prepayment", "Zero-rated prepayment at 15%", set_text("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID", "Z")),
    M("prepaid-e-rate", "BR-KSA-77", "final_invoice_with_prepayment", "Exempt prepayment at 15%", set_text("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID", "E")),
    M("prepaid-o-rate", "BR-KSA-78", "final_invoice_with_prepayment", "Out-of-scope prepayment at 15%", set_text("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID", "O")),
    M("gross-price-mismatch", "BR-KSA-EN16931-07", "standard_invoice", "Gross price minus discount != net price", insert_xml(f"{L1}/cac:Price/cbc:PriceAmount", "<cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator><cbc:Amount currencyID=\"SAR\">1.00</cbc:Amount><cbc:BaseAmount currencyID=\"SAR\">9999.00</cbc:BaseAmount></cac:AllowanceCharge>")),
    M("o-with-s-allowance", "BR-O-13", "mixed_categories", "S allowance on an invoice with an O breakdown", insert_xml("cac:PaymentMeans", ac_xml(False, "10.00", "S", "15.00"))),
    M("z-allowance-rate", "BR-Z-06", "export_zero_rated", "Zero-rated allowance at 5%", insert_xml("cac:PaymentMeans", ac_xml(False, "10.00", "Z", "5.00"))),
    M("z-charge-rate", "BR-Z-07", "export_zero_rated", "Zero-rated charge at 5%", insert_xml("cac:PaymentMeans", ac_xml(True, "10.00", "Z", "5.00"))),
    M("e-allowance-rate", "BR-E-06", "mixed_categories", "Exempt allowance at 5%", insert_xml("cac:PaymentMeans", ac_xml(False, "10.00", "E", "5.00"))),
    M("e-charge-rate", "BR-E-07", "mixed_categories", "Exempt charge at 5%", insert_xml("cac:PaymentMeans", ac_xml(True, "10.00", "E", "5.00"))),
    M("o-allowance-rate", "BR-KSA-12", "mixed_categories", "Out-of-scope allowance at 5%", insert_xml("cac:PaymentMeans", ac_xml(False, "10.00", "O", "5.00"))),
    M("o-charge-rate", "BR-KSA-13", "mixed_categories", "Out-of-scope charge at 5%", insert_xml("cac:PaymentMeans", ac_xml(True, "10.00", "O", "5.00"))),
    M("edu-no-buyer-name", "BR-KSA-25", "simplified_private_education", "EDU simplified invoice without buyer name", chain(remove(f"{BUYER}/cac:PartyLegalEntity"))),
    M("edu-no-nat-id", "BR-KSA-49", "simplified_private_education", "EDU invoice without national ID", set_attr(f"{BUYER}/cac:PartyIdentification/cbc:ID", "schemeID", "IQA")),
    M("type-not-1001", "BR-CL-01", "standard_invoice", "Invoice type code 999", set_text("cbc:InvoiceTypeCode", "999")),
    M("pm-not-4461", "BR-CL-16", "standard_invoice", "Payment means code ABC", set_text("cac:PaymentMeans/cbc:PaymentMeansCode", "ABC")),
    M("pm-not-ksa", "BR-KSA-16", "standard_invoice", "Payment means 20 (valid UNCL4461, not in KSA subset)", set_text("cac:PaymentMeans/cbc:PaymentMeansCode", "20")),
    M("category-not-5305", "BR-CL-18", "standard_invoice", "Line VAT category XX", set_text(f"{L1}/cac:Item/cac:ClassifiedTaxCategory/cbc:ID", "XX")),
    M("price-level-charge", "BR-KSA-EN16931-06", "standard_invoice", "Price-level charge (ChargeIndicator true)", insert_xml(f"{L1}/cac:Price/cbc:PriceAmount", "<cac:AllowanceCharge><cbc:ChargeIndicator>true</cbc:ChargeIndicator><cbc:Amount currencyID=\"SAR\">0.00</cbc:Amount></cac:AllowanceCharge>")),
    # Security Features Implementation Standard (signed simplified invoices)
    M("tamper-after-signing", "SFIS-STAMP-INVOICE-DIGEST", "simplified_invoice", "Item name changed after signing", set_text(f"{L1}/cac:Item/cbc:Name", "Changed after signing")),
    M("tamper-signing-time", "SFIS-STAMP-PROPERTIES-DIGEST", "simplified_invoice", "SigningTime changed after signing", set_text(f"{XSIG}/ds:Object/xades:QualifyingProperties/xades:SignedProperties/xades:SignedSignatureProperties/xades:SigningTime", "2020-01-01T00:00:00Z")),
    M("forged-signature", "SFIS-STAMP-SIGNATURE-VALUE", "simplified_invoice", "SignatureValue replaced", set_text(f"{XSIG}/ds:SignatureValue", "MEUCIQDf2N6yLmQnZ0qkJk4jF3hP2dQ7yYB3l2b7m5v3j2tW9QIgFhBw2O5kV2z3jYh8m2B4jQv0YJ7k3d2YH9l6m1n2p3Q=")),
    M("wrong-cert-digest", "SFIS-STAMP-SIGNING-CERT", "simplified_invoice", "CertDigest altered", set_text(f"{XSIG}//xades:CertDigest/ds:DigestValue", "AAAA")),
    M("rsa-method", "SFIS-STAMP-ALGORITHMS", "simplified_invoice", "SignatureMethod rsa-sha256", set_attr(f"{XSIG}/ds:SignedInfo/ds:SignatureMethod", "Algorithm", "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256")),
    M("no-ds-signature", "SFIS-STAMP-STRUCTURE", "simplified_invoice", "ds:Signature removed from the stamp", remove(XSIG)),
    M("qr-not-tlv", "SFIS-QR-FORMAT", "standard_invoice", "QR is base64 of a truncated TLV", set_text(QR_VALUE, "AQVBYmM=")),
    M("qr-wrong-total", "SFIS-QR-INVOICE-FIELDS", "standard_invoice", "QR tag 4 total differs from BT-112", set_text(QR_VALUE, "ARNFeGFtcGxlIFRyYWRpbmcgQ28uAg8zMTAxMjM0NTY3MDAwMDMDEzIwMjYtMTEtMjBUMTA6MTU6MzAEBDEuMDAFBDAuMTU=")),
    M("qr-wrong-hash", "SFIS-QR-STAMP-FIELDS", "simplified_invoice", "QR rebuilt with a wrong tag 6 hash", lambda root: _rewrite_qr(root, {6: b"wrong-hash"})),
    # schema
    M("xsd-order", "UBL-2.1-XSD", "standard_invoice", "cbc:UUID moved before cbc:ID", lambda root: root.find(f"{{{NS['cbc']}}}ProfileID").addnext(root.find(f"{{{NS['cbc']}}}UUID"))),
]


def _rewrite_qr(root, changes):
    from src.security.qr import decode_tlv, encode_tlv

    node = _nodes(root, QR_VALUE)[0]
    fields = decode_tlv(node.text)
    fields.update(changes)
    node.text = encode_tlv(fields)


def build_mutated(mutation: Mutation, seed: int = 0) -> etree._Element:
    root = build_invoice(S.SCENARIOS[mutation.scenario](seed) if mutation.scenario in S.SCENARIOS else getattr(S, mutation.scenario)(seed))
    mutation.apply(root)
    return root
