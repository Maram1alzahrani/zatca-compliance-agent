# What was wrong in v1 and what v2 changes

## Problems found in v1

| # | Problem | Evidence |
| --- | --- | --- |
| 1 | Only 8 home-made checks (`MVP-XML-001` … `MVP-VAT-TOTAL-001`) covered about 25 of the 181 official rules. | `src/validators/checks.py` in v1 |
| 2 | Only one document type (standard 388 invoice, SAR, 15 % VAT) was accepted. Simplified invoices, credit and debit notes, prepayments, exports, zero-rated, exempt and out-of-scope supplies, allowances and charges were all "out of scope". | `MVP-TYPE-001` |
| 3 | The official source files were not in the repository, so no citation could be checked. Page references were off by one ("PDF page 57" for a rule printed on page 56; the PDF has no cover offset). | v1 `kb/rules/verified_mvp_rules.yaml` |
| 4 | Invoices labelled valid in the v1 dataset still broke official rules. They had no supply date (BR-KSA-15), no invoice counter (BR-KSA-33), no previous-invoice hash (BR-KSA-61), no QR (BR-KSA-27) and an empty `PartyLegalEntity` (BR-KSA-F-03). The reported 100 % scores only measured agreement with v1's own eight checks. | `data/synthetic/v1/...invoice_0001.xml` |
| 5 | BT-110 was read from the `TaxTotal` *without* subtotals (BT-111, the SAR amount). That is wrong for any invoice whose currency is not SAR. | v1 `parse_invoice` |
| 6 | Line-net rounding did not follow section 9.3 (round the price×quantity part first). | v1 `validate_lines` |
| 7 | Seller address, building number, postal code, other seller ID, buyer address, buyer ID, UUID format, issue time, ProfileID, tax currency, line VAT amounts and the KSA decimal and format rules were not checked at all. | — |
| 8 | Security artefacts (ICV, PIH, QR, stamp) were deferred entirely, including the hash algorithm the standard spells out in BR-KSA-26. | v1 `unverified_and_deferred.yaml` |
| 9 | The SDK command builder broke on file paths containing spaces. | `tests/test_sdk_oracle.py` reproduces it |

## What v2 does

* Downloads and checksums the official PDF and XLSX, and generates the rule
  catalog and data dictionary from them (`scripts/build_official_catalog.py`,
  checked in CI).
* Implements **175 of the 181** section-13 rules under their **official IDs**,
  plus UBL 2.1 XSD. Each result carries the rule text, section, page and
  source URL. The other 6 are listed with a reason (`src/validators/coverage.py`).
* Covers all six KSA document types: 388, 381, 383 and 386, each as standard
  (01) or simplified (02). It also covers the transaction flags (third party,
  nominal, export, summary, self-billed), the S/Z/E/O categories with
  exemption codes, document and line allowances and charges, prepayment
  adjustment lines, and any ISO 4217 invoice currency with SAR as the tax
  currency.
* Applies character limits for every field, taken from the Data Dictionary
  (BR-KSA-F-06).
* Computes the invoice hash exactly as BR-KSA-26 describes and verifies PIH
  chains across a sequence (`scripts/verify_hash_chain.py`).
* Extends automatic correction from 2 rule groups to every derived amount
  defined by a formula (20 rules). It still never touches primary inputs and
  still requires approval and writes to a copy.
* Rebuilds the retrieval corpus from the catalog (182 records) with Arabic
  query expansion.
* Adds a new benchmark: 45 conforming documents and 534 mutated ones, with at
  least one negative test for every implemented rule. This benchmark is still
  in-family; the independent check is the SDK comparison.

## After the official SDK was added (same day)

* Rule IDs, error/warning flags and code lists were read from the SDK Schematron (`scripts/extract_sdk_rules.py`). This implemented BR-CL-01, BR-CL-16, BR-CL-18 and BR-KSA-16, and settled BR-KSA-EN16931-06: only `false` is allowed, as the standard's own example shows. Coverage is now **180 of 181**.
* Each result now carries the SDK severity when the rule exists in the SDK.
* Fixed `GLOBAL VALIDATION RESULT = …` parsing (the SDK prints `=`, the old parser expected `-`) and made the oracle survive SDK crashes.
* The generator now also fills the optional additional number and region, so the standard samples pass the 2021 SDK as well.
* The SDK comparison results are in `docs/SDK_COMPARISON.md`.

## Security Features Standard (same day)

* Downloaded the ZATCA Security Features Implementation Standard v1.2 and added 10 requirements, 9 of them implemented: XAdES structure, algorithms, invoice digest, SignedProperties digest, signature value, signing certificate, and QR format, invoice fields and stamp fields.
* Fixed the invoice-hash whitespace defect found by comparing with the SDK.
* Generated simplified invoices are now really signed (test identity) and carry a 9-tag QR.
* Auto-correction is refused on signed invoices, because editing one would break its stamp, and QR tags 1-5 of unsigned invoices are re-encoded after corrections.
* Two-way signature interoperability with the SDK is documented in `docs/SDK_COMPARISON.md`.
