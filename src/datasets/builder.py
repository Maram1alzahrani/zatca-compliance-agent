"""Build schema-ordered UBL 2.1 invoices that follow the ZATCA calculation rules.

Every amount is derived with the formulas of the XML Implementation Standard
v1.2 (sections 9 and 10). Security artefacts are structural placeholders:
the QR payload is a TLV with tags 1-5 and the cryptographic stamp block has
the constant identifiers of BR-KSA-28/29/30 but no real XAdES signature, so
generated documents must never be submitted to ZATCA.
"""

from __future__ import annotations

import base64
import uuid as uuidlib
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from lxml import etree

from src.parsers import NS
from src.security import INITIAL_PIH, invoice_hash
from src.security.qr import encode_tlv
from src.security.xades import load_test_identity, public_key_der, sign_invoice


def q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    return format(q2(value), "f")


@dataclass
class Party:
    name: str
    vat: str | None
    id_scheme: str | None = None
    id_value: str | None = None
    street: str = "King Fahd Road"
    building: str = "1234"
    district: str = "Al Olaya"
    city: str = "Riyadh"
    postal: str = "12345"
    additional_number: str | None = "5678"
    region: str | None = "Riyadh Region"
    country: str = "SA"
    include_address: bool = True


@dataclass
class Line:
    name: str
    quantity: Decimal
    price: Decimal
    category: str = "S"
    rate: Decimal = Decimal("15.00")
    base_quantity: Decimal | None = None
    allowance: Decimal | None = None
    charge: Decimal | None = None
    unit: str = "PCE"


@dataclass
class DocAllowanceCharge:
    charge: bool
    amount: Decimal
    category: str = "S"
    rate: Decimal = Decimal("15.00")
    reason: str = "Discount"
    reason_code: str = "95"


@dataclass
class Prepayment:
    invoice_id: str
    issue_date: str
    issue_time: str
    taxable: Decimal
    rate: Decimal = Decimal("15.00")
    category: str = "S"


@dataclass
class InvoiceSpec:
    number: str
    issue_date: str
    issue_time: str
    type_code: str = "388"
    transaction: str = "0100000"
    currency: str = "SAR"
    counter: int = 1
    previous_hash: str = INITIAL_PIH
    uuid: str | None = None
    seller: Party = field(default_factory=lambda: Party("Example Trading Co.", "310123456700003", "CRN", "1010010000"))
    buyer: Party | None = field(default_factory=lambda: Party("Example Buyer LLC", "311111111100003", None, None, "Prince Sultan Street", "2322", "Al Murabba", "Riyadh", "23333"))
    lines: list[Line] = field(default_factory=list)
    allowances_charges: list[DocAllowanceCharge] = field(default_factory=list)
    supply_date: str | None = None
    supply_end_date: str | None = None
    billing_reference: str | None = None
    note_reason: str | None = None
    payment_means_code: str | None = "10"
    exemption: dict[str, tuple[str, str]] = field(default_factory=dict)
    prepayment: Prepayment | None = None
    sign: bool | None = None


def _el(parent, tag: str, text: str | None = None, **attrs):
    prefix, local = tag.split(":")
    node = etree.SubElement(parent, f"{{{NS[prefix]}}}{local}")
    for key, value in attrs.items():
        node.set(key, value)
    if text is not None:
        node.text = text
    return node


def _amount(parent, tag: str, value: Decimal, currency: str):
    return _el(parent, tag, fmt(value), currencyID=currency)


def _tax_category(parent, tag: str, category: str, rate: Decimal | None, exemption: tuple[str, str] | None = None):
    node = _el(parent, tag)
    _el(node, "cbc:ID", category)
    if rate is not None:
        _el(node, "cbc:Percent", fmt(rate))
    if exemption:
        _el(node, "cbc:TaxExemptionReasonCode", exemption[0])
        _el(node, "cbc:TaxExemptionReason", exemption[1])
    scheme = _el(node, "cac:TaxScheme")
    _el(scheme, "cbc:ID", "VAT")
    return node


def _party(parent, role: str, party: Party):
    wrapper = _el(parent, f"cac:{role}")
    node = _el(wrapper, "cac:Party")
    if party.id_scheme and party.id_value:
        ident = _el(node, "cac:PartyIdentification")
        _el(ident, "cbc:ID", party.id_value, schemeID=party.id_scheme)
    if party.include_address:
        address = _el(node, "cac:PostalAddress")
        _el(address, "cbc:StreetName", party.street)
        _el(address, "cbc:BuildingNumber", party.building)
        # Optional in the 2023 Data Dictionary (KSA-23/KSA-19, BT-39/BT-54) but
        # required by the 2021 SDK Schematron, so samples satisfy both.
        if party.additional_number:
            _el(address, "cbc:PlotIdentification", party.additional_number)
        _el(address, "cbc:CitySubdivisionName", party.district)
        _el(address, "cbc:CityName", party.city)
        _el(address, "cbc:PostalZone", party.postal)
        if party.region:
            _el(address, "cbc:CountrySubentity", party.region)
        country = _el(address, "cac:Country")
        _el(country, "cbc:IdentificationCode", party.country)
    if party.vat:
        scheme = _el(node, "cac:PartyTaxScheme")
        _el(scheme, "cbc:CompanyID", party.vat)
        tax = _el(scheme, "cac:TaxScheme")
        _el(tax, "cbc:ID", "VAT")
    if party.name:
        legal = _el(node, "cac:PartyLegalEntity")
        _el(legal, "cbc:RegistrationName", party.name)


def _qr_payload(spec: InvoiceSpec, total: Decimal, vat: Decimal) -> str:
    fields = [spec.seller.name, spec.seller.vat or "", f"{spec.issue_date}T{spec.issue_time}", fmt(total), fmt(vat)]
    payload = b""
    for tag, value in enumerate(fields, start=1):
        raw = value.encode("utf-8")
        payload += bytes([tag, len(raw)]) + raw
    return base64.b64encode(payload).decode("ascii")


def line_net(line: Line) -> Decimal:
    base = line.base_quantity or Decimal(1)
    return q2(q2(line.price / base * line.quantity) - (line.allowance or 0) + (line.charge or 0))


def _build_unsigned(spec: InvoiceSpec) -> etree._Element:
    currency = spec.currency
    nsmap = {None: NS["ubl"], "cac": NS["cac"], "cbc": NS["cbc"], "ext": NS["ext"]}
    root = etree.Element(f"{{{NS['ubl']}}}Invoice", nsmap=nsmap)
    signed = spec.transaction.startswith("02") if spec.sign is None else spec.sign

    if signed:
        extensions = _el(root, "ext:UBLExtensions")
        extension = _el(extensions, "ext:UBLExtension")
        _el(extension, "ext:ExtensionURI", "urn:oasis:names:specification:ubl:dsig:enveloped:xades")
        content = _el(extension, "ext:ExtensionContent")
        signatures = etree.SubElement(content, f"{{{NS['sig']}}}UBLDocumentSignatures", nsmap={"sig": NS["sig"], "sac": NS["sac"], "sbc": NS["sbc"]})
        info = etree.SubElement(signatures, f"{{{NS['sac']}}}SignatureInformation")
        _el(info, "cbc:ID", "urn:oasis:names:specification:ubl:signature:1")
        etree.SubElement(info, f"{{{NS['sbc']}}}ReferencedSignatureID").text = "urn:oasis:names:specification:ubl:signature:Invoice"

    _el(root, "cbc:ProfileID", "reporting:1.0")
    _el(root, "cbc:ID", spec.number)
    _el(root, "cbc:UUID", spec.uuid or str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, f"zatca-synthetic:{spec.number}")))
    _el(root, "cbc:IssueDate", spec.issue_date)
    _el(root, "cbc:IssueTime", spec.issue_time)
    _el(root, "cbc:InvoiceTypeCode", spec.type_code, name=spec.transaction)
    _el(root, "cbc:DocumentCurrencyCode", currency)
    _el(root, "cbc:TaxCurrencyCode", "SAR")
    if spec.billing_reference:
        ref = _el(root, "cac:BillingReference")
        doc = _el(ref, "cac:InvoiceDocumentReference")
        _el(doc, "cbc:ID", spec.billing_reference)
    icv = _el(root, "cac:AdditionalDocumentReference")
    _el(icv, "cbc:ID", "ICV")
    _el(icv, "cbc:UUID", str(spec.counter))
    pih = _el(root, "cac:AdditionalDocumentReference")
    _el(pih, "cbc:ID", "PIH")
    attachment = _el(pih, "cac:Attachment")
    _el(attachment, "cbc:EmbeddedDocumentBinaryObject", spec.previous_hash, mimeCode="text/plain")
    qr = _el(root, "cac:AdditionalDocumentReference")
    _el(qr, "cbc:ID", "QR")
    qr_attachment = _el(qr, "cac:Attachment")
    qr_value = _el(qr_attachment, "cbc:EmbeddedDocumentBinaryObject", "", mimeCode="text/plain")
    if signed:
        signature = _el(root, "cac:Signature")
        _el(signature, "cbc:ID", "urn:oasis:names:specification:ubl:signature:Invoice")
        _el(signature, "cbc:SignatureMethod", "urn:oasis:names:specification:ubl:dsig:enveloped:xades")

    _party(root, "AccountingSupplierParty", spec.seller)
    # UBL requires AccountingCustomerParty and BR-KSA-F-03 forbids empty
    # elements, so a B2C document still names its (possibly walk-in) buyer.
    _party(root, "AccountingCustomerParty", spec.buyer or Party("Walk-in customer", None, include_address=False))
    if spec.supply_date or spec.supply_end_date:
        delivery = _el(root, "cac:Delivery")
        if spec.supply_date:
            _el(delivery, "cbc:ActualDeliveryDate", spec.supply_date)
        if spec.supply_end_date:
            _el(delivery, "cbc:LatestDeliveryDate", spec.supply_end_date)
    if spec.payment_means_code or spec.note_reason:
        means = _el(root, "cac:PaymentMeans")
        _el(means, "cbc:PaymentMeansCode", spec.payment_means_code or "10")
        if spec.note_reason:
            _el(means, "cbc:InstructionNote", spec.note_reason)
    for item in spec.allowances_charges:
        node = _el(root, "cac:AllowanceCharge")
        _el(node, "cbc:ChargeIndicator", "true" if item.charge else "false")
        if item.charge:
            _el(node, "cbc:AllowanceChargeReasonCode", item.reason_code)
        _el(node, "cbc:AllowanceChargeReason", item.reason)
        _amount(node, "cbc:Amount", item.amount, currency)
        _tax_category(node, "cac:TaxCategory", item.category, item.rate)

    # ---- totals --------------------------------------------------------------
    nets = [line_net(line) for line in spec.lines]
    groups: dict[tuple[str, Decimal], Decimal] = {}
    for line, net in zip(spec.lines, nets):
        key = (line.category, q2(line.rate))
        groups[key] = groups.get(key, Decimal(0)) + net
    for item in spec.allowances_charges:
        key = (item.category, q2(item.rate))
        groups[key] = groups.get(key, Decimal(0)) + (item.amount if item.charge else -item.amount)
    line_total = q2(sum(nets, Decimal(0)))
    allowance_total = q2(sum((i.amount for i in spec.allowances_charges if not i.charge), Decimal(0)))
    charge_total = q2(sum((i.amount for i in spec.allowances_charges if i.charge), Decimal(0)))
    exclusive = q2(line_total - allowance_total + charge_total)
    subtotal_rows = []
    for (category, rate), taxable in groups.items():
        tax = q2(taxable * rate / Decimal(100)) if category == "S" else Decimal(0)
        subtotal_rows.append((category, rate, q2(taxable), tax))
    tax_total = q2(sum((row[3] for row in subtotal_rows), Decimal(0)))
    inclusive = q2(exclusive + tax_total)
    prepaid = Decimal(0)
    if spec.prepayment:
        p = spec.prepayment
        prepaid = q2(p.taxable + q2(p.taxable * p.rate / Decimal(100)))
    payable = q2(inclusive - prepaid)

    total_with = _el(root, "cac:TaxTotal")
    _amount(total_with, "cbc:TaxAmount", tax_total, currency)
    for category, rate, taxable, tax in subtotal_rows:
        sub = _el(total_with, "cac:TaxSubtotal")
        _amount(sub, "cbc:TaxableAmount", taxable, currency)
        _amount(sub, "cbc:TaxAmount", tax, currency)
        _tax_category(sub, "cac:TaxCategory", category, rate, spec.exemption.get(category))
    total_sar = _el(root, "cac:TaxTotal")
    _amount(total_sar, "cbc:TaxAmount", tax_total, "SAR")

    totals = _el(root, "cac:LegalMonetaryTotal")
    _amount(totals, "cbc:LineExtensionAmount", line_total, currency)
    _amount(totals, "cbc:TaxExclusiveAmount", exclusive, currency)
    _amount(totals, "cbc:TaxInclusiveAmount", inclusive, currency)
    _amount(totals, "cbc:AllowanceTotalAmount", allowance_total, currency)
    if charge_total:
        _amount(totals, "cbc:ChargeTotalAmount", charge_total, currency)
    _amount(totals, "cbc:PrepaidAmount", prepaid, currency)
    _amount(totals, "cbc:PayableAmount", payable, currency)

    for index, (line, net) in enumerate(zip(spec.lines, nets), start=1):
        node = _el(root, "cac:InvoiceLine")
        _el(node, "cbc:ID", str(index))
        _el(node, "cbc:InvoicedQuantity", format(line.quantity, "f"), unitCode=line.unit)
        _amount(node, "cbc:LineExtensionAmount", net, currency)
        for amount, is_charge in ((line.allowance, False), (line.charge, True)):
            if amount:
                ac = _el(node, "cac:AllowanceCharge")
                _el(ac, "cbc:ChargeIndicator", "true" if is_charge else "false")
                if is_charge:
                    _el(ac, "cbc:AllowanceChargeReasonCode", "CG")
                _el(ac, "cbc:AllowanceChargeReason", "Cleaning" if is_charge else "Discount")
                _amount(ac, "cbc:Amount", amount, currency)
        line_vat = q2(net * line.rate / Decimal(100)) if line.category == "S" else Decimal(0)
        line_tax = _el(node, "cac:TaxTotal")
        _amount(line_tax, "cbc:TaxAmount", line_vat, currency)
        _amount(line_tax, "cbc:RoundingAmount", q2(net + line_vat), currency)
        item = _el(node, "cac:Item")
        _el(item, "cbc:Name", line.name)
        _tax_category(item, "cac:ClassifiedTaxCategory", line.category, line.rate)
        price = _el(node, "cac:Price")
        _amount(price, "cbc:PriceAmount", line.price, currency)
        if line.base_quantity is not None:
            _el(price, "cbc:BaseQuantity", format(line.base_quantity, "f"), unitCode=line.unit)

    if spec.prepayment:
        p = spec.prepayment
        node = _el(root, "cac:InvoiceLine")
        _el(node, "cbc:ID", str(len(spec.lines) + 1))
        _el(node, "cbc:InvoicedQuantity", "0.00", unitCode="PCE")
        _amount(node, "cbc:LineExtensionAmount", Decimal(0), currency)
        ref = _el(node, "cac:DocumentReference")
        _el(ref, "cbc:ID", p.invoice_id)
        _el(ref, "cbc:IssueDate", p.issue_date)
        _el(ref, "cbc:IssueTime", p.issue_time)
        _el(ref, "cbc:DocumentTypeCode", "386")
        tax = _el(node, "cac:TaxTotal")
        _amount(tax, "cbc:TaxAmount", Decimal(0), currency)
        _amount(tax, "cbc:RoundingAmount", Decimal(0), currency)
        sub = _el(tax, "cac:TaxSubtotal")
        _amount(sub, "cbc:TaxableAmount", p.taxable, currency)
        _amount(sub, "cbc:TaxAmount", q2(p.taxable * p.rate / Decimal(100)), currency)
        _tax_category(sub, "cac:TaxCategory", p.category, p.rate)
        item = _el(node, "cac:Item")
        _el(item, "cbc:Name", "Prepayment adjustment")
        _tax_category(item, "cac:ClassifiedTaxCategory", p.category, p.rate)
        price = _el(node, "cac:Price")
        _amount(price, "cbc:PriceAmount", Decimal(0), currency)

    qr_value.text = _qr_payload(spec, inclusive, tax_total)
    return root


def build_invoice(spec: InvoiceSpec) -> etree._Element:
    """Build the invoice; documents with a stamp get a real XAdES signature from the test identity."""
    root = _build_unsigned(spec)
    signed = spec.transaction.startswith("02") if spec.sign is None else spec.sign
    if not signed:
        return root
    # Sign the document exactly as it will be serialized (the hash covers whitespace).
    root = etree.fromstring(to_bytes(root))
    key, cert = load_test_identity()
    signing_time = f"{spec.issue_date}T{spec.issue_time.rstrip('Z')}Z"
    digest, signature = sign_invoice(root, key, cert, signing_time)
    fields: dict[int, bytes | str] = {
        1: spec.seller.name,
        2: spec.seller.vat or "",
        3: f"{spec.issue_date}T{spec.issue_time}",
        4: root.xpath("string(cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount)", namespaces=NS),
        5: root.xpath("string(cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount)", namespaces=NS),
        6: digest,
        7: signature,
        8: public_key_der(cert),
    }
    if spec.transaction.startswith("02"):
        fields[9] = cert.signature
    qr = root.xpath("cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject", namespaces=NS)[0]
    qr.text = encode_tlv(fields)
    return root


def to_bytes(root: etree._Element) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def chain(specs: list[InvoiceSpec]) -> list[etree._Element]:
    """Build a sequence whose ICV increments and whose PIH links to the previous invoice."""
    roots = []
    previous = INITIAL_PIH
    for counter, spec in enumerate(specs, start=1):
        spec.counter = counter
        spec.previous_hash = previous
        # Hash the document exactly as it will be stored: pretty-printing adds
        # whitespace text nodes that are part of the canonical form.
        root = etree.fromstring(to_bytes(build_invoice(spec)))
        roots.append(root)
        previous = invoice_hash(root)
    return roots
