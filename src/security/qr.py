"""QR code TLV payload (Security Features Implementation Standard v1.2, section 4, p.25-26).

Tags 1-5 are single-byte tag, single-byte length, UTF-8 value. Tags 6-9 carry
the invoice hash, ECDSA signature, public key and (for simplified documents)
the signature of the cryptographic stamp issued by ZATCA's technical CA.
The whole payload is Base64 and at most 700 characters.
"""

from __future__ import annotations

import base64
import binascii

MAX_QR_CHARS = 700  # p.25

TAG_NAMES = {
    1: "Seller's name",
    2: "VAT registration number of the seller",
    3: "Time stamp of the invoice (ISO 8601)",
    4: "Invoice total (with VAT)",
    5: "VAT total (BT-110)",
    6: "Hash of XML invoice",
    7: "ECDSA signature of the XML hash",
    8: "ECDSA public key",
    9: "Signature of the cryptographic stamp issued by ZATCA's technical CA",
}


class QrError(ValueError):
    pass


def encode_tlv(fields: dict[int, bytes | str]) -> str:
    payload = b""
    for tag in sorted(fields):
        value = fields[tag]
        raw = value.encode("utf-8") if isinstance(value, str) else value
        if len(raw) > 255:
            raise QrError(f"Tag {tag} value is longer than 255 bytes.")
        payload += bytes([tag, len(raw)]) + raw
    return base64.b64encode(payload).decode("ascii")


def decode_tlv(text: str) -> dict[int, bytes]:
    try:
        payload = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise QrError("QR value is not valid Base64.") from exc
    fields: dict[int, bytes] = {}
    index = 0
    while index < len(payload):
        if index + 2 > len(payload):
            raise QrError(f"Truncated TLV header at byte {index}.")
        tag, length = payload[index], payload[index + 1]
        value = payload[index + 2 : index + 2 + length]
        if len(value) != length:
            raise QrError(f"Tag {tag} declares {length} bytes but only {len(value)} remain.")
        if tag in fields:
            raise QrError(f"Tag {tag} appears more than once.")
        fields[tag] = value
        index += 2 + length
    return fields
