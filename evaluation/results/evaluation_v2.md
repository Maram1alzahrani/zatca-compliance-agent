# Evaluation v2 (synthetic, in-family)

Validation date: 2026-11-29

| Measure | Result |
| --- | --- |
| Implemented rules (section 13 + Security Features Standard) | 189 of 191 |
| Rules with at least one negative test | 189 |
| Conforming documents passing every rule | 45 / 45 |
| Mutations whose target rule fired | 576 / 576 (100.00%) |
| Derivable mutations corrected and re-validated clean | 63 / 63 |
| Non-derivable mutations correctly refused auto-correction | 513 / 513 |
| Originals unchanged after correction | 63 / 63 |
| Hash chain (PIH links to previous invoice) | all linked over 5 invoices |

## How to read this

The generator, mutations and engine were all written from the same ZATCA documents, so these numbers show that each rule fires when its condition is broken and stays silent on conforming documents. They do not show agreement with the official ZATCA SDK; run `scripts/run_external_sdk_benchmark.py` on SDK samples for that.

Rules that most often fail together with a target (expected consequences, such as totals after a line amount changes):

- UBL-2.1-XSD: 60
- BR-S-08: 50
- SFIS-QR-INVOICE-FIELDS: 45
- SFIS-QR-STAMP-FIELDS: 27
- BR-CO-15: 27
- BR-CO-14: 27
- BR-CO-13: 23
- SFIS-STAMP-INVOICE-DIGEST: 21
- BR-CO-17: 21
- BR-CO-16: 18
- BR-CO-11: 18
- BR-CO-12: 18
- BR-KSA-F-03: 12
- BR-S-09: 12
- BR-KSA-EN16931-05: 12
