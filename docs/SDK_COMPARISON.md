# Comparison with the official ZATCA SDK

SDK used: `zatca-envoice-sdk-203`, downloaded by the user from the ZATCA
Compliance and Enablement Toolbox. It contains `cli-3.0.8` and the Schematron
files `20210819_ZATCA_E-invoice_Validation_Rules.xsl` and
`CEN-EN16931-UBL.xsl`. Their checksums are recorded in
`kb/catalog/sdk_rules.json`.

**Version gap.** The SDK's KSA rules are dated 19 Aug 2021. This engine follows
the XML Implementation Standard v1.2 of 19 May 2023. 42 of the standard's
rules do not exist in this SDK (all prepayment rules, BR-KSA-F-03/05/06,
BR-KSA-70, BR-KSA-81, BR-KSA-83 and others), and the SDK still contains
rules that v1.2 no longer lists (BR-KSA-50, BR-KSA-62, BR-KSA-64/65 and
others). Where the two disagree, the engine follows the newer standard.

## 1. Conforming samples (`scripts/run_external_sdk_benchmark.py`)

All 15 scenarios pass this engine. The SDK's verdicts:

| Sample | SDK | Reason for any difference |
| --- | --- | --- |
| standard_invoice, standard_credit_note, standard_debit_note, foreign_currency, final_invoice_with_prepayment | **PASSED** | — |
| simplified_invoice, simplified_credit_note, simplified_summary | FAILED (BR-KSA-50) | The 2021 rule requires the line VAT amount to equal net × rate / 100 *exactly, without rounding* (74.97 × 15 % = 11.2455 ≠ 11.25). BR-KSA-50 is not in v1.2, and section 10 of v1.2 requires two-decimal rounding. |
| simplified_debit_note, simplified_private_education | no verdict | After passing XSD, EN and KSA, the SDK tries to build a QR from the cryptographic stamp and fails: the generated stamp is a structural placeholder with no XAdES signature. |
| export_zero_rated | FAILED (BR-KSA-62) | The 2021 rule tests the export flag together with a country code, and fails on a correctly flagged export (`0100100`, buyer country AE). The rule is not in v1.2. |
| mixed_categories | FAILED (BR-O-02/05/11/12, BR-S-10) | The 2021 EN16931 Schematron does not allow category O next to other categories or next to a seller VAT number, which contradicts BR-KSA-39 (seller VAT is mandatory). Its BR-S-10 fires whenever *any* exemption reason exists in the invoice, even on the E or O breakdown. v1.2 lists only BR-O-01/08/09/13. |
| prepayment_invoice | FAILED (BR-KSA-05) | Type code 386 was added to the KSA list after 2021. |
| line_allowance_charge, with_document_allowance_and_charge | crash (`SaxonApiException`) | The 2021 Schematron calls `string-length()` on a sequence and crashes whenever an invoice has more than one allowance/charge amount. This is a defect in the SDK, not in the invoice. |

## 2. Every mutation (`scripts/run_sdk_rule_comparison.py`)

The 183 rule-targeted mutations (seed 0) were run through the SDK. This engine
flagged the target rule in 183 / 183.

| SDK outcome | Cases | Meaning |
| --- | ---: | --- |
| Same rule ID reported | **99** | Agreement. |
| Rejected under a related rule ID | 9 | For example BR-10 instead of BR-KSA-10, BR-CO-10 instead of BR-KSA-EN16931-11, BR-CL-03 instead of BR-KSA-CL-01, and `KSA-13 PIH is inValid` for BR-KSA-26. The SDK also rejected the document. |
| Accepted the document | 6 | See below. |
| Stopped at XSD | 16 | Removing a UBL-mandatory element (ID, IssueDate, a line amount…) fails the schema, and the SDK runs no business rules after an XSD failure. This engine still reports the business rule. |
| SDK crash | 11 | The `string-length()` defect above, in documents with both an allowance and a charge. |
| Rule not in this SDK | 42 | Rules added after 2021. |

Of the 114 cases where the SDK actually evaluated the rule, it rejected the
document in **108 (94.7 %)** and named the same rule in **99 (86.8 %)**.

### The 6 documents the SDK accepted

Each is explained by the 2021 Schematron itself (assertions in `kb/catalog/sdk_rules.json`):

| Rule | v1.2 requirement | 2021 SDK assertion |
| --- | --- | --- |
| BR-KSA-03 | UUID contains only letters, digits and dashes | `matches(cbc:UUID, '^[\w.-]+')` anchors only the start, so `abc_123!` passes. |
| BR-KSA-08 | Seller ID "must exist only once" | Checks the scheme and characters of each ID; does not count them. |
| BR-KSA-CL-02 | All `currencyID` equal the invoice currency | Tests `//cbc:DocumentCurrencyCode/@currencyID`, an attribute that never exists, so it never fires. |
| BR-KSA-51, BR-KSA-53, BR-KSA-27 | Line totals / QR on every invoice | Not raised for a standard (01) invoice in this SDK run. |

## 3. Cryptographic stamp and QR (`scripts/run_sdk_signature_interop.py`)

| Direction | Result |
| --- | --- |
| SDK signs our 6 samples with its test certificate → this engine verifies the stamp | **6 / 6** pass all six SFIS-STAMP checks. The invoice hash computed here equals the SDK's digest byte for byte. |
| This project's signer signs 5 simplified samples with the SDK's test key → SDK `-validate` | In every case where the SDK reached its SIGNATURE stage (2 / 2): `XSD ✓ EN ✓ KSA ✓ QR ✓ SIGNATURE ✓ PIH ✓`, **GLOBAL VALIDATION RESULT = PASSED**. The other 3 stopped earlier at the 2021-only BR-KSA-50 (unrounded line VAT). |

Three details came out of this work:

* A real defect in v2.0 was found and fixed: the invoice hash dropped the whitespace after the removed blocks. The XPath transform keeps it. After the fix the hash equals the SDK's exactly.
* The SignedProperties and CertDigest digests use base64 of the *hex* SHA-256; the signature is ECDSA-SHA256 over the 32-byte invoice hash. The SDK expects the issuer name in the form `CN=…, DC=…`.
* SDK 3.0.8 lays out QR tags 7-9 as public key, r and s. The 2023 standard lays them out as signature, public key and certificate signature. The engine follows the standard and explains the difference when it meets the old layout.

## Conclusion

On every rule the two validators share, no case was found where the SDK
rejected a document that this engine accepted. Every difference traces to
one of three causes: the SDK's rules are two years older than the standard,
an assertion in the 2021 Schematron is weaker or defective, or the generated
security artefacts are placeholders.

**Next step:** repeat this comparison with a newer SDK (rules aligned with
v1.2), if ZATCA publishes one on the toolbox page.
