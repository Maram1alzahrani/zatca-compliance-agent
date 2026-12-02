# Architecture

```mermaid
flowchart TD
    PDF["ZATCA XML Implementation Standard v1.2 (PDF)"] --> B["scripts/build_official_catalog.py"]
    XLSX["ZATCA Data Dictionary (XLSX)"] --> B
    B --> CAT["kb/catalog: 181 rules, 150 terms, code lists"]
    X["Invoice XML"] --> P["Hardened parser (no DTD, no entities, 5 MB cap)"]
    P --> XSD["UBL 2.1 XSD"]
    P --> CTX["InvoiceContext: type, subtype, flags, XPath helpers"]
    CAT --> ENG["Rule engine: 180 implementations keyed by official ID"]
    CTX --> ENG
    ENG --> REP["ValidationReport: PASS / FAIL / NOT_APPLICABLE / NOT_RUN, with page citations"]
    REP --> AG["ComplianceAgent (deterministic tool order)"]
    CAT --> RAG["Evidence retriever: exact ID + BM25, Arabic glossary"]
    RAG --> AG
    AG --> EXP["Explanations (optional LLM rewrites wording only)"]
    AG --> COR["Correction planner: derived amounts only"]
    COR --> APP{"Human approval"}
    APP -- yes --> COPY["Write corrected copy, re-validate"]
    AG --> OUT["JSON / Markdown report, Streamlit UI"]
```

## Modules

| Path | Responsibility |
| --- | --- |
| `src/parsers/ubl_invoice.py` | Secure parsing and a read-only summary (`CanonicalInvoice`). |
| `src/validators/catalog.py` | Loads the catalog and checks it was generated from the manifest's files. |
| `src/validators/context.py` | Document profile (type code, KSA-2 subtype and flags, Data Dictionary column), XPath helpers, half-up rounding. |
| `src/validators/rules/` | `core` (identity, dates, parties), `calc` (totals, lines, VAT categories, allowances and charges), `formats` (decimals, code lists, formats, character limits), `security` (ICV, PIH, QR, stamp), `prepayment`. |
| `src/validators/coverage.py` | The one rule that is not executed, with the reason. |
| `src/validators/engine.py` | Runs XSD plus every rule. A rule that raises an error becomes `NOT_RUN` and never hides other results. |
| `src/security/invoice_hash.py` | BR-KSA-26 invoice hash and PIH checks. |
| `src/security/xades.py`, `qr.py` | XAdES stamp verification and test signing; QR TLV encode/decode (Security Features Standard). |
| `src/rag/` | Evidence corpus built from the catalog and search. |
| `src/corrections/engine.py` | Recalculates derived amounts in formula order, then applies the patches atomically to a copy. |
| `src/agent/` | Tool-registry agent, explanation service, optional OpenAI adapter. |
| `src/datasets/` | Invoice builder, 15 scenarios, 183 mutations. |
| `evaluation/` | Benchmark pipeline and SDK comparison. |

## Rule applicability

Each implementation declares an `applies(context)` predicate taken from the
rule text, for example "KSA-2 positions 1–2 = 01", "type code 381 or 383",
"buyer country is SA", or "an E breakdown exists". Rules that do not apply
are reported as `NOT_APPLICABLE` rather than passed. The overall result is a
pass only when every applicable rule passes.

## Correction order

line net (BR-KSA-EN16931-11) → KSA-12 (BR-KSA-51) → BT-106 → BT-107/108 →
BT-109 → per-category BT-116 → BT-117 → BT-110 → BT-112 → prepayment KSA-32
and BT-113 → BT-115.

Correction is attempted only when every failing rule is in this derivable
set. A finding on any primary input (identity, dates, quantities, prices,
rates, codes) blocks correction and sends the invoice to human review.
