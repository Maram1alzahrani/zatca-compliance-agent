"""XAdES cryptographic stamp: verification and test signing.

Structure, transforms and algorithms follow the ZATCA Security Features
Implementation Standard v1.2 (19 May 2023), sections 2.2.1 (req. 10-17,
p.12-13) and 2.3.3 (p.19-22). Two digest encodings follow the convention of
the official ZATCA SDK, which the standard does not spell out:

* SignedProperties digest: base64 of the *hex* SHA-256 of the
  SignedProperties text as it appears in the document, with the xades and ds
  namespaces declared on its elements.
* SigningCertificate CertDigest: base64 of the hex SHA-256 of the Base64
  certificate text.

The signature value is ECDSA-SHA256 over the 32-byte invoice hash (the
Reference #1 digest), not over SignedInfo. Both conventions were confirmed by
verifying an invoice signed by SDK 3.0.8 (tests/test_xades.py).

The signing helpers exist only to produce test documents with a locally
generated, self-signed certificate. They are not a ZATCA onboarding
substitute.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from lxml import etree

from src.parsers import NS
from src.security.invoice_hash import invoice_hash

DS = "http://www.w3.org/2000/09/xmldsig#"
XADES = "http://uri.etsi.org/01903/v1.3.2#"
NSX = {**NS, "ds": DS, "xades": XADES}

C14N11 = "http://www.w3.org/2006/12/xml-c14n11"
XPATH_TRANSFORM = "http://www.w3.org/TR/1999/REC-xpath-19991116"
ECDSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"
REQUIRED_XPATHS = (
    "not(//ancestor-or-self::ext:UBLExtensions)",
    "not(//ancestor-or-self::cac:Signature)",
    "not(//ancestor-or-self::cac:AdditionalDocumentReference[cbc:ID='QR'])",
)
SIGNATURE = "ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/sig:UBLDocumentSignatures/sac:SignatureInformation/ds:Signature"


def hex_b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).hexdigest().encode("ascii")).decode("ascii")


def signed_properties_text(raw: str) -> str | None:
    """The SignedProperties element as written, with namespaces declared per element."""
    match = re.search(r"<xades:SignedProperties\b.*?</xades:SignedProperties>", raw, re.S)
    if not match:
        return None
    text = match.group(0)
    text = text.replace("<xades:SignedProperties ", f'<xades:SignedProperties xmlns:xades="{XADES}" ', 1)
    return re.sub(r"<ds:(\w+)(\s|>|/)", lambda m: f'<ds:{m.group(1)} xmlns:ds="{DS}"{m.group(2)}', text)


def certificate_digest(cert_b64: str) -> str:
    return hex_b64(cert_b64.strip().encode("ascii"))


@dataclass
class StampParts:
    signature: etree._Element | None
    certificate: x509.Certificate | None = None
    certificate_b64: str | None = None
    signature_value: bytes | None = None
    errors: list[str] = field(default_factory=list)


def stamp_parts(root: etree._Element) -> StampParts:
    nodes = root.xpath(SIGNATURE, namespaces=NSX)
    if not nodes:
        return StampParts(None, errors=["No ds:Signature inside UBLExtensions/UBLDocumentSignatures/SignatureInformation."])
    parts = StampParts(nodes[0])
    cert_text = nodes[0].xpath("ds:KeyInfo/ds:X509Data/ds:X509Certificate/text()", namespaces=NSX)
    if cert_text:
        parts.certificate_b64 = "".join(cert_text[0].split())
        try:
            parts.certificate = x509.load_der_x509_certificate(base64.b64decode(parts.certificate_b64))
        except (ValueError, binascii.Error) as exc:
            parts.errors.append(f"X509Certificate cannot be decoded: {type(exc).__name__}.")
    value = nodes[0].xpath("ds:SignatureValue/text()", namespaces=NSX)
    if value:
        try:
            parts.signature_value = base64.b64decode("".join(value[0].split()), validate=True)
        except (binascii.Error, ValueError):
            parts.errors.append("SignatureValue is not valid Base64.")
    return parts


# ---------------------------------------------------------------- checks (each returns a list of problems)
def check_structure(root) -> list[str]:
    parts = stamp_parts(root)
    if parts.signature is None:
        return parts.errors
    sig = parts.signature
    required = {
        "ds:SignedInfo": "ds:SignedInfo",
        "ds:SignedInfo/ds:CanonicalizationMethod": "CanonicalizationMethod",
        "ds:SignedInfo/ds:SignatureMethod": "SignatureMethod",
        "ds:SignatureValue": "SignatureValue",
        "ds:KeyInfo/ds:X509Data/ds:X509Certificate": "KeyInfo/X509Data/X509Certificate",
        "ds:Object/xades:QualifyingProperties/xades:SignedProperties/xades:SignedSignatureProperties/xades:SigningTime": "SigningTime",
        "ds:Object/xades:QualifyingProperties/xades:SignedProperties/xades:SignedSignatureProperties/xades:SigningCertificate": "SigningCertificate",
    }
    problems = [f"{label} is missing." for path, label in required.items() if not sig.xpath(path, namespaces=NSX)]
    references = sig.xpath("ds:SignedInfo/ds:Reference", namespaces=NSX)
    if len(references) < 2:
        problems.append(f"At least two ds:Reference elements are required; found {len(references)}.")
    return problems + parts.errors


def check_algorithms(root) -> list[str]:
    parts = stamp_parts(root)
    if parts.signature is None:
        return []
    sig = parts.signature
    problems = []
    method = sig.xpath("string(ds:SignedInfo/ds:SignatureMethod/@Algorithm)", namespaces=NSX)
    if method != ECDSA_SHA256:
        problems.append(f"SignatureMethod is {method!r}; ECDSA with SHA-256 is required.")
    for digest in sig.xpath(".//ds:DigestMethod/@Algorithm", namespaces=NSX):
        if digest != SHA256:
            problems.append(f"DigestMethod {digest!r} is not SHA-256.")
    if parts.certificate is not None:
        key = parts.certificate.public_key()
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.key_size != 256:
            problems.append("The signing key is not a 256-bit elliptic-curve key.")
    return problems


def check_invoice_digest(root) -> list[str]:
    parts = stamp_parts(root)
    if parts.signature is None:
        return []
    references = parts.signature.xpath("ds:SignedInfo/ds:Reference[@URI='']", namespaces=NSX)
    if not references:
        return ["No ds:Reference with URI=\"\" (the signed invoice data) was found."]
    reference = references[0]
    problems = []
    xpaths = [" ".join(x.split()) for x in reference.xpath("ds:Transforms/ds:Transform/ds:XPath/text()", namespaces=NSX)]
    for required in REQUIRED_XPATHS:
        if required not in xpaths:
            problems.append(f"Transform {required} is missing.")
    algorithms = reference.xpath("ds:Transforms/ds:Transform/@Algorithm", namespaces=NSX)
    if C14N11 not in algorithms:
        problems.append("Canonicalization transform xml-c14n11 is missing.")
    declared = reference.xpath("string(ds:DigestValue)", namespaces=NSX).strip()
    expected = invoice_hash(root)
    if declared != expected:
        problems.append(f"Invoice digest {declared!r} does not match the recomputed hash {expected!r}: the invoice changed after signing.")
    return problems


def check_signed_properties_digest(root, raw: str) -> list[str]:
    parts = stamp_parts(root)
    if parts.signature is None:
        return []
    declared = parts.signature.xpath("string(ds:SignedInfo/ds:Reference[@URI='#xadesSignedProperties']/ds:DigestValue)", namespaces=NSX).strip()
    if not declared:
        return ["No ds:Reference to #xadesSignedProperties was found."]
    text = signed_properties_text(raw)
    if text is None:
        return ["xades:SignedProperties was not found with the expected xades/ds prefixes."]
    expected = hex_b64(text.encode("utf-8"))
    return [] if declared == expected else ["SignedProperties digest does not match: the signed properties changed after signing."]


def check_signature_value(root) -> list[str]:
    parts = stamp_parts(root)
    if parts.signature is None:
        return []
    if parts.certificate is None or parts.signature_value is None:
        return ["Certificate or SignatureValue is missing or undecodable."] + parts.errors
    digest = parts.signature.xpath("string(ds:SignedInfo/ds:Reference[@URI='']/ds:DigestValue)", namespaces=NSX).strip()
    try:
        parts.certificate.public_key().verify(parts.signature_value, base64.b64decode(digest), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, binascii.Error, TypeError, AttributeError):
        return ["SignatureValue does not verify with the certificate's public key."]
    return []


def check_certificate_digest(root) -> list[str]:
    parts = stamp_parts(root)
    if parts.signature is None or parts.certificate_b64 is None:
        return []
    declared = parts.signature.xpath("string(.//xades:SigningCertificate/xades:Cert/xades:CertDigest/ds:DigestValue)", namespaces=NSX).strip()
    expected = certificate_digest(parts.certificate_b64)
    problems = [] if declared == expected else ["SigningCertificate CertDigest does not match the certificate in KeyInfo."]
    serial = parts.signature.xpath("string(.//xades:IssuerSerial/ds:X509SerialNumber)", namespaces=NSX).strip()
    if parts.certificate is not None and serial and serial != str(parts.certificate.serial_number):
        problems.append("IssuerSerial/X509SerialNumber does not match the certificate.")
    return problems


# ---------------------------------------------------------------- test signing (local, self-signed)
def generate_test_identity(common_name: str = "TEST ONLY - not issued by ZATCA") -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256K1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name), x509.NameAttribute(NameOID.COUNTRY_NAME, "SA")])
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=3650))
        .sign(key, hashes.SHA256())
    )
    return key, cert


SIGNATURE_TEMPLATE = """<ds:Signature xmlns:ds="{ds}" Id="signature">
                        <ds:SignedInfo>
                            <ds:CanonicalizationMethod Algorithm="{c14n}"/>
                            <ds:SignatureMethod Algorithm="{ecdsa}"/>
                            <ds:Reference Id="invoiceSignedData" URI="">
                                <ds:Transforms>
                                    <ds:Transform Algorithm="{xpath}">
                                        <ds:XPath>not(//ancestor-or-self::ext:UBLExtensions)</ds:XPath>
                                    </ds:Transform>
                                    <ds:Transform Algorithm="{xpath}">
                                        <ds:XPath>not(//ancestor-or-self::cac:Signature)</ds:XPath>
                                    </ds:Transform>
                                    <ds:Transform Algorithm="{xpath}">
                                        <ds:XPath>not(//ancestor-or-self::cac:AdditionalDocumentReference[cbc:ID='QR'])</ds:XPath>
                                    </ds:Transform>
                                    <ds:Transform Algorithm="{c14n}"/>
                                </ds:Transforms>
                                <ds:DigestMethod Algorithm="{sha}"/>
                                <ds:DigestValue>{invoice_digest}</ds:DigestValue>
                            </ds:Reference>
                            <ds:Reference Type="http://www.w3.org/2000/09/xmldsig#SignatureProperties" URI="#xadesSignedProperties">
                                <ds:DigestMethod Algorithm="{sha}"/>
                                <ds:DigestValue>{properties_digest}</ds:DigestValue>
                            </ds:Reference>
                        </ds:SignedInfo>
                        <ds:SignatureValue>{signature_value}</ds:SignatureValue>
                        <ds:KeyInfo>
                            <ds:X509Data>
                                <ds:X509Certificate>{certificate}</ds:X509Certificate>
                            </ds:X509Data>
                        </ds:KeyInfo>
                        <ds:Object>
                            <xades:QualifyingProperties xmlns:xades="{xades}" Target="signature">
                                {signed_properties}
                            </xades:QualifyingProperties>
                        </ds:Object>
                    </ds:Signature>"""

SIGNED_PROPERTIES_TEMPLATE = """<xades:SignedProperties Id="xadesSignedProperties">
                                    <xades:SignedSignatureProperties>
                                        <xades:SigningTime>{signing_time}</xades:SigningTime>
                                        <xades:SigningCertificate>
                                            <xades:Cert>
                                                <xades:CertDigest>
                                                    <ds:DigestMethod Algorithm="{sha}"/>
                                                    <ds:DigestValue>{cert_digest}</ds:DigestValue>
                                                </xades:CertDigest>
                                                <xades:IssuerSerial>
                                                    <ds:X509IssuerName>{issuer}</ds:X509IssuerName>
                                                    <ds:X509SerialNumber>{serial}</ds:X509SerialNumber>
                                                </xades:IssuerSerial>
                                            </xades:Cert>
                                        </xades:SigningCertificate>
                                    </xades:SignedSignatureProperties>
                                </xades:SignedProperties>"""


def issuer_name(cert: x509.Certificate) -> str:
    """Issuer DN in the form the official SDK writes and compares (e.g. "CN=..., DC=gov")."""
    return ", ".join(rdn.rfc4514_string() for rdn in reversed(cert.issuer.rdns))


def sign_invoice(root: etree._Element, key: ec.EllipticCurvePrivateKey, cert: x509.Certificate, signing_time: str) -> tuple[str, bytes]:
    """Insert a XAdES stamp into root (in place). Returns (invoice hash, signature bytes).

    root must already contain ext:UBLExtensions/.../sac:SignatureInformation
    and is expected to have been parsed from its final serialization, because
    the invoice hash depends on the exact whitespace.
    """
    digest = invoice_hash(root)
    signature_value = key.sign(base64.b64decode(digest), ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    cert_b64 = base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode("ascii")
    properties = SIGNED_PROPERTIES_TEMPLATE.format(
        signing_time=signing_time,
        sha=SHA256,
        cert_digest=certificate_digest(cert_b64),
        issuer=issuer_name(cert),
        serial=cert.serial_number,
    )
    properties_digest = hex_b64(signed_properties_text(properties).encode("utf-8"))
    xml = SIGNATURE_TEMPLATE.format(
        ds=DS, xades=XADES, c14n=C14N11, ecdsa=ECDSA_SHA256, xpath=XPATH_TRANSFORM, sha=SHA256,
        invoice_digest=digest,
        properties_digest=properties_digest,
        signature_value=base64.b64encode(signature_value).decode("ascii"),
        certificate=cert_b64,
        signed_properties=properties,
    )
    info = root.xpath("ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/sig:UBLDocumentSignatures/sac:SignatureInformation", namespaces=NSX)[0]
    for existing in info.xpath("ds:Signature", namespaces=NSX):
        info.remove(existing)
    node = etree.fromstring(xml)
    node.tail = "\n                "
    info.append(node)
    return digest, signature_value


def public_key_der(cert: x509.Certificate) -> bytes:
    return cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


TEST_PKI = __import__("pathlib").Path(__file__).resolve().parents[2] / "resources" / "test_pki"


def load_test_identity() -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = serialization.load_pem_private_key((TEST_PKI / "test_signing_key.pem").read_bytes(), password=None)
    cert = x509.load_pem_x509_certificate((TEST_PKI / "test_signing_cert.pem").read_bytes())
    return key, cert
