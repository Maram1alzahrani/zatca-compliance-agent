"""Invoice counter, previous invoice hash, QR and cryptographic stamp structure."""

from __future__ import annotations

import base64
import binascii
import re

from src.security import decode_pih
from src.validators.catalog import code_lists
from src.validators.context import InvoiceContext
from src.validators.registry import rule
from src.validators.result import Coverage


ICV = "cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID"
PIH = "cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject"
QR = "cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject"
SIGNATURES = "ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/sig:UBLDocumentSignatures"


@rule("BR-KSA-33")
def ksa_33(c):
    return [] if c.text(ICV) else ["Invoice counter value (KSA-16, AdditionalDocumentReference ID=ICV) is missing."]


@rule("BR-KSA-34", applies=lambda c: c.exists(ICV))
def ksa_34(c):
    value = c.text(ICV) or ""
    return [] if re.fullmatch(r"[0-9]+", value) else [f"Invoice counter value {value!r} must contain only digits."]


@rule("BR-KSA-61")
def ksa_61(c):
    return [] if c.text(PIH) else ["Previous invoice hash (KSA-13, AdditionalDocumentReference ID=PIH) is missing."]


@rule(
    "BR-KSA-26",
    applies=lambda c: c.exists(PIH),
    coverage=Coverage.PARTIAL,
    note="Checks that KSA-13 is base64 of a SHA-256 value. Whether it equals the hash of the previous invoice can only be checked across a sequence; use scripts/verify_hash_chain.py.",
)
def ksa_26(c):
    ok, reason = decode_pih(c.text(PIH) or "")
    return [] if ok else [f"Previous invoice hash is {reason}."]


@rule(
    "BR-KSA-27",
    note="Presence and base64Binary. The TLV content is checked by SFIS-QR-FORMAT, SFIS-QR-INVOICE-FIELDS and SFIS-QR-STAMP-FIELDS (Security Features Standard section 4).",
)
def ksa_27(c):
    value = c.text(QR)
    if not value:
        return ["QR code (KSA-14, AdditionalDocumentReference ID=QR) is missing."]
    try:
        base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return ["QR code is not valid base64Binary."]
    return []


def stamp(c: InvoiceContext) -> bool:
    return c.stamp_present()


@rule("BR-KSA-60", applies=lambda c: c.is_simplified)
def ksa_60(c):
    return [] if c.stamp_present() else ["Cryptographic stamp (KSA-15, UBLExtensions/UBLDocumentSignatures) is missing."]


CONSTANTS = code_lists()["signature_constants"]["values"]


@rule("BR-KSA-28", applies=stamp)
def ksa_28(c):
    value = c.text(f"{SIGNATURES}/sac:SignatureInformation/cbc:ID")
    expected = CONSTANTS["signature_information_id"]
    return [] if value == expected else [f"SignatureInformation ID is {value!r}; must be {expected!r}."]


@rule("BR-KSA-29", applies=stamp)
def ksa_29(c):
    expected = CONSTANTS["referenced_signature_id"]
    problems = []
    referenced = c.text(f"{SIGNATURES}/sac:SignatureInformation/sbc:ReferencedSignatureID")
    if referenced != expected:
        problems.append(f"ReferencedSignatureID is {referenced!r}; must be {expected!r}.")
    signature_id = c.text("cac:Signature/cbc:ID")
    if signature_id != expected:
        problems.append(f"cac:Signature/cbc:ID is {signature_id!r}; must be {expected!r}.")
    return problems


@rule("BR-KSA-30", applies=lambda c: c.stamp_present() or c.exists("cac:Signature"))
def ksa_30(c):
    value = c.text("cac:Signature/cbc:SignatureMethod")
    expected = CONSTANTS["signature_method"]
    return [] if value == expected else [f"cac:Signature/cbc:SignatureMethod is {value!r}; must be {expected!r}."]


# ---------------------------------------------------------------- Security Features Implementation Standard v1.2
from decimal import Decimal, InvalidOperation  # noqa: E402

from src.security import invoice_hash  # noqa: E402
from src.security import xades  # noqa: E402
from src.security.qr import MAX_QR_CHARS, QrError, decode_tlv  # noqa: E402


def has_ds_signature(c: InvoiceContext) -> bool:
    return c.exists(xades.SIGNATURE)


@rule("SFIS-STAMP-STRUCTURE", applies=lambda c: c.is_simplified or c.stamp_present())
def sfis_structure(c):
    return xades.check_structure(c.root)


@rule("SFIS-STAMP-ALGORITHMS", applies=has_ds_signature)
def sfis_algorithms(c):
    return xades.check_algorithms(c.root)


@rule("SFIS-STAMP-INVOICE-DIGEST", applies=has_ds_signature)
def sfis_invoice_digest(c):
    return xades.check_invoice_digest(c.root)


@rule(
    "SFIS-STAMP-PROPERTIES-DIGEST",
    applies=has_ds_signature,
    note="Digest encoding (base64 of the hex SHA-256 of the SignedProperties text) follows the official ZATCA SDK, verified on an SDK-signed invoice.",
)
def sfis_properties_digest(c):
    return xades.check_signed_properties_digest(c.root, c.raw)


@rule("SFIS-STAMP-SIGNATURE-VALUE", applies=has_ds_signature, note="ECDSA-SHA256 over the 32-byte invoice hash, as produced by the official ZATCA SDK.")
def sfis_signature_value(c):
    return xades.check_signature_value(c.root)


@rule("SFIS-STAMP-SIGNING-CERT", applies=has_ds_signature)
def sfis_signing_cert(c):
    return xades.check_certificate_digest(c.root)


def _qr_fields(c: InvoiceContext):
    value = c.text(QR)
    if not value:
        return None, "QR is missing."
    try:
        return decode_tlv(value), None
    except QrError as exc:
        return None, str(exc)


def _same_number(a: bytes, b: str | None) -> bool:
    try:
        return b is not None and Decimal(a.decode("utf-8")) == Decimal(b)
    except (InvalidOperation, UnicodeDecodeError):
        return False


@rule("SFIS-QR-FORMAT", applies=lambda c: c.exists(QR))
def sfis_qr_format(c):
    value = c.text(QR) or ""
    problems = []
    if len(value) > MAX_QR_CHARS:
        problems.append(f"QR is {len(value)} characters; the maximum is {MAX_QR_CHARS}.")
    _, error = _qr_fields(c)
    if error:
        problems.append(error)
    return problems


@rule("SFIS-QR-INVOICE-FIELDS", applies=lambda c: c.exists(QR))
def sfis_qr_invoice_fields(c):
    fields, error = _qr_fields(c)
    if fields is None:
        return []  # reported by SFIS-QR-FORMAT
    problems = [f"QR tag {tag} is missing." for tag in range(1, 6) if tag not in fields]
    seller = "cac:AccountingSupplierParty/cac:Party"
    expected_text = {
        1: c.text(f"{seller}/cac:PartyLegalEntity/cbc:RegistrationName"),
        2: c.text(f"{seller}/cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID"),
    }
    for tag, expected in expected_text.items():
        if tag in fields and fields[tag].decode("utf-8", errors="replace") != (expected or ""):
            problems.append(f"QR tag {tag} is {fields[tag].decode('utf-8', errors='replace')!r}; the invoice has {expected!r}.")
    if 3 in fields:
        stamp = fields[3].decode("utf-8", errors="replace")
        issued = f"{c.text('cbc:IssueDate')}T{(c.text('cbc:IssueTime') or '').rstrip('Z')}"
        if stamp.rstrip("Z") != issued:
            problems.append(f"QR tag 3 time stamp {stamp!r} does not match IssueDate/IssueTime {issued!r}.")
    if 4 in fields and not _same_number(fields[4], c.text("cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount")):
        problems.append(f"QR tag 4 total {fields[4]!r} does not match BT-112.")
    if 5 in fields and not _same_number(fields[5], c.text("cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount")):
        problems.append(f"QR tag 5 VAT total {fields[5]!r} does not match BT-110.")
    return problems


@rule("SFIS-QR-STAMP-FIELDS", applies=lambda c: c.exists(QR) and has_ds_signature(c))
def sfis_qr_stamp_fields(c):
    fields, _ = _qr_fields(c)
    if fields is None:
        return []
    parts = xades.stamp_parts(c.root)
    problems = []
    digest = invoice_hash(c.root)
    if 6 not in fields:
        problems.append("QR tag 6 (hash of XML invoice) is missing.")
    elif fields[6] not in (digest.encode("ascii"), base64.b64decode(digest)):
        problems.append("QR tag 6 does not equal the invoice hash.")
    public_key = xades.public_key_der(parts.certificate) if parts.certificate is not None else None
    if 7 not in fields:
        problems.append("QR tag 7 (ECDSA signature) is missing.")
    elif fields[7] != parts.signature_value:
        if public_key is not None and fields[7] == public_key:
            problems.append("QR tag 7 holds the public key: this is the older SDK 3.0.8 layout (7 = key, 8/9 = signature r/s). The 2023 standard requires 7 = signature, 8 = public key, 9 = certificate signature.")
        else:
            problems.append("QR tag 7 does not equal ds:SignatureValue.")
    if 8 not in fields:
        problems.append("QR tag 8 (public key) is missing.")
    elif public_key is not None and fields[8] != public_key and not (7 in fields and fields[7] == public_key):
        problems.append("QR tag 8 does not equal the certificate's public key.")
    if c.is_simplified:
        if 9 not in fields:
            problems.append("QR tag 9 (certificate signature) is required for simplified documents.")
        elif parts.certificate is not None and fields[9] != parts.certificate.signature and not (7 in fields and fields[7] == public_key):
            problems.append("QR tag 9 does not equal the signature of the stamp certificate.")
    return problems
