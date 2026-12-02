"""Official rules that are deliberately not executed, with the reason.

Every rule in kb/catalog/official_rules.json must be either implemented in
src/validators/rules/ or listed here (enforced by tests/test_catalog.py).
"""

from __future__ import annotations

NOT_IMPLEMENTED: dict[str, dict[str, str]] = {
    "BR-KSA-CL-06": {
        "status": "PENDING_CODE_LIST",
        "reason": "Needs the UNTDID 7161 charge-reason code list. The standard only links to UNECE (p.65), UNECE blocks automated download, and the available SDK (rules dated 2021-08-19) does not contain it.",
    },
    "SFIS-STAMP-CHAIN": {
        "status": "NEEDS_ZATCA_TRUST_ANCHOR",
        "reason": "Path validation to ZATCA's CA and the CRL/OCSP revocation check (Security Features Standard req. 14 and 17, p.12-13) need ZATCA's CA certificates and network access to its CRL/OCSP endpoints. The signature is verified against the certificate it carries, but that certificate's issuer is not validated.",
    },
}
