"""Hardened UBL 2.1 Invoice parsing and a read-only summary model.

Validation rules operate directly on the XML tree with namespace-aware XPath,
the same model the official ZATCA Schematron uses. The canonical summary is
for display, reporting and correction targeting only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from src.models import CanonicalInvoice, InvoiceLine, InvoiceParty, InvoiceTotals, VatBreakdown


NS = {
    "ubl": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
    "sig": "urn:oasis:names:specification:ubl:schema:xsd:CommonSignatureComponents-2",
    "sac": "urn:oasis:names:specification:ubl:schema:xsd:SignatureAggregateComponents-2",
    "sbc": "urn:oasis:names:specification:ubl:schema:xsd:SignatureBasicComponents-2",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
    "xades": "http://uri.etsi.org/01903/v1.3.2#",
}

INVOICE_TAG = f"{{{NS['ubl']}}}Invoice"
MAX_INPUT_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ParseOutcome:
    invoice: CanonicalInvoice | None
    document: etree._ElementTree | None
    error: str | None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def secure_parser() -> etree.XMLParser:
    return etree.XMLParser(
        resolve_entities=False,
        load_dtd=False,
        dtd_validation=False,
        no_network=True,
        huge_tree=False,
        remove_comments=False,
        remove_pis=False,
    )


def text(node: etree._Element, path: str) -> str | None:
    values = node.xpath(path, namespaces=NS)
    if not values:
        return None
    value = values[0]
    if isinstance(value, etree._Element):
        value = value.text
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def _party(root: etree._Element, role: str) -> InvoiceParty:
    base = f"cac:{role}/cac:Party"
    return InvoiceParty(
        name=text(root, f"{base}/cac:PartyLegalEntity/cbc:RegistrationName"),
        vat_number=text(root, f"{base}/cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID"),
        other_id=text(root, f"{base}/cac:PartyIdentification/cbc:ID"),
        other_id_scheme=text(root, f"{base}/cac:PartyIdentification/cbc:ID/@schemeID"),
        street=text(root, f"{base}/cac:PostalAddress/cbc:StreetName"),
        building_number=text(root, f"{base}/cac:PostalAddress/cbc:BuildingNumber"),
        district=text(root, f"{base}/cac:PostalAddress/cbc:CitySubdivisionName"),
        city=text(root, f"{base}/cac:PostalAddress/cbc:CityName"),
        postal_code=text(root, f"{base}/cac:PostalAddress/cbc:PostalZone"),
        country_code=text(root, f"{base}/cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
    )


def summarize(root: etree._Element) -> CanonicalInvoice:
    lines = []
    for line in root.xpath("cac:InvoiceLine", namespaces=NS):
        lines.append(
            InvoiceLine(
                line_id=text(line, "cbc:ID"),
                quantity=text(line, "cbc:InvoicedQuantity"),
                unit_code=text(line, "cbc:InvoicedQuantity/@unitCode"),
                item_name=text(line, "cac:Item/cbc:Name"),
                net_price=text(line, "cac:Price/cbc:PriceAmount"),
                price_base_quantity=text(line, "cac:Price/cbc:BaseQuantity"),
                net_amount=text(line, "cbc:LineExtensionAmount"),
                vat_category_code=text(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:ID"),
                vat_rate=text(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"),
                vat_amount=text(line, "cac:TaxTotal/cbc:TaxAmount"),
                amount_with_vat=text(line, "cac:TaxTotal/cbc:RoundingAmount"),
                is_prepayment=bool(line.xpath("cac:DocumentReference", namespaces=NS)),
            )
        )
    breakdowns = tuple(
        VatBreakdown(
            category_code=text(node, "cac:TaxCategory/cbc:ID"),
            rate=text(node, "cac:TaxCategory/cbc:Percent"),
            taxable_amount=text(node, "cbc:TaxableAmount"),
            tax_amount=text(node, "cbc:TaxAmount"),
            exemption_reason_code=text(node, "cac:TaxCategory/cbc:TaxExemptionReasonCode"),
            exemption_reason=text(node, "cac:TaxCategory/cbc:TaxExemptionReason"),
        )
        for node in root.xpath("cac:TaxTotal/cac:TaxSubtotal", namespaces=NS)
    )
    totals_node = root.find("cac:LegalMonetaryTotal", namespaces=NS)
    totals = None
    if totals_node is not None:
        totals = InvoiceTotals(
            line_extension_amount=text(totals_node, "cbc:LineExtensionAmount"),
            allowance_total_amount=text(totals_node, "cbc:AllowanceTotalAmount"),
            charge_total_amount=text(totals_node, "cbc:ChargeTotalAmount"),
            tax_exclusive_amount=text(totals_node, "cbc:TaxExclusiveAmount"),
            tax_amount=text(root, "cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount"),
            tax_amount_in_tax_currency=text(root, "cac:TaxTotal[not(cac:TaxSubtotal)]/cbc:TaxAmount"),
            tax_inclusive_amount=text(totals_node, "cbc:TaxInclusiveAmount"),
            prepaid_amount=text(totals_node, "cbc:PrepaidAmount"),
            payable_rounding_amount=text(totals_node, "cbc:PayableRoundingAmount"),
            payable_amount=text(totals_node, "cbc:PayableAmount"),
        )
    return CanonicalInvoice(
        profile_id=text(root, "cbc:ProfileID"),
        invoice_number=text(root, "cbc:ID"),
        uuid=text(root, "cbc:UUID"),
        issue_date=text(root, "cbc:IssueDate"),
        issue_time=text(root, "cbc:IssueTime"),
        invoice_type_code=text(root, "cbc:InvoiceTypeCode"),
        transaction_code=text(root, "cbc:InvoiceTypeCode/@name"),
        document_currency_code=text(root, "cbc:DocumentCurrencyCode"),
        tax_currency_code=text(root, "cbc:TaxCurrencyCode"),
        billing_reference=text(root, "cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID"),
        invoice_counter=text(root, "cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID"),
        supply_date=text(root, "cac:Delivery/cbc:ActualDeliveryDate"),
        seller=_party(root, "AccountingSupplierParty"),
        buyer=_party(root, "AccountingCustomerParty"),
        lines=tuple(lines),
        vat_breakdowns=breakdowns,
        totals=totals,
    )


def parse_bytes(payload: bytes) -> ParseOutcome:
    if len(payload) > MAX_INPUT_BYTES:
        return ParseOutcome(None, None, f"Input exceeds {MAX_INPUT_BYTES} bytes.")
    head = payload[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in payload.upper():
        return ParseOutcome(None, None, "DOCTYPE and entity declarations are not accepted.")
    try:
        root = etree.fromstring(payload, secure_parser())
    except etree.XMLSyntaxError as exc:
        return ParseOutcome(None, None, str(exc))
    document = root.getroottree()
    if root.tag != INVOICE_TAG:
        return ParseOutcome(
            None,
            document,
            "Root element is not a UBL 2.1 Invoice (urn:oasis:names:specification:ubl:schema:xsd:Invoice-2).",
        )
    return ParseOutcome(summarize(root), document, None)


def parse_invoice(path: Path) -> ParseOutcome:
    try:
        payload = Path(path).read_bytes()
    except OSError as exc:
        return ParseOutcome(None, None, str(exc))
    return parse_bytes(payload)
