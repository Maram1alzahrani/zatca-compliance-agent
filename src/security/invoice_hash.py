"""Invoice hash per BR-KSA-26 (XML Implementation Standard v1.2, p.53).

Steps quoted by the standard:
  1. Remove the <ext:UBLExtensions/> block
  2. Remove the <cac:AdditionalDocumentReference/> block where <cbc:ID/> = QR
  3. Remove the <cac:Signature/> block
  4. Canonicalize the Invoice using the C14N11 standard
  5. Hash the resulting string using SHA256 to a binary object
  6. Base64 encode the binary object to generate the digest value

lxml exposes inclusive C14N 1.0, which differs from C14N 1.1 only in xml:id /
xml:base / xml:space inheritance; e-invoices do not use these attributes, so
the result is the same for conforming invoices. Confirm against the official
SDK (-generateHash) before relying on it operationally.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib

from lxml import etree

from src.parsers import NS


INITIAL_PIH = "NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0NjcyOWQ3M2EyN2ZiNTdlOQ=="


def canonical_bytes(root: etree._Element) -> bytes:
    clone = copy.deepcopy(root)
    for path in ("ext:UBLExtensions", "cac:AdditionalDocumentReference[cbc:ID='QR']", "cac:Signature"):
        for node in clone.xpath(path, namespaces=NS):
            # The XMLDSig XPath transform (Security Features Standard p.20-21)
            # drops the element but keeps the whitespace text that follows it.
            # lxml's remove() would drop that tail too, so move it first.
            parent = node.getparent()
            if node.tail:
                previous = node.getprevious()
                if previous is not None:
                    previous.tail = (previous.tail or "") + node.tail
                else:
                    parent.text = (parent.text or "") + node.tail
            parent.remove(node)
    return etree.tostring(clone, method="c14n", exclusive=False, with_comments=False)


def invoice_hash(root: etree._Element) -> str:
    """Base64 of the SHA-256 digest bytes of the canonical invoice (steps 1-6)."""
    return base64.b64encode(hashlib.sha256(canonical_bytes(root)).digest()).decode("ascii")


def decode_pih(value: str) -> tuple[bool, str]:
    """Check that a previous invoice hash is base64 of a SHA-256 value.

    The standard's own initial value is base64 of the 64-character hex digest
    of "0", while its steps describe base64 of the 32-byte binary digest, so
    both encodings are accepted.
    """
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return False, "not valid base64"
    if len(raw) == 32:
        return True, "base64 of a 32-byte SHA-256 digest"
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return False, f"decodes to {len(raw)} bytes, expected 32 bytes or 64 hex characters"
    if len(text) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in text):
        return True, "base64 of a 64-character hex SHA-256 digest"
    return False, f"decodes to {len(raw)} bytes, expected 32 bytes or 64 hex characters"


def matches_previous(pih: str, previous_root: etree._Element) -> bool:
    """True when pih equals the previous invoice's hash in either accepted encoding."""
    digest = hashlib.sha256(canonical_bytes(previous_root)).digest()
    candidates = {
        base64.b64encode(digest).decode("ascii"),
        base64.b64encode(digest.hex().encode("ascii")).decode("ascii"),
    }
    return pih in candidates
