# ZATCA E-Invoicing Compliance Agent

[![Tests](https://github.com/Maram1alzahrani/zatca-compliance-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/Maram1alzahrani/zatca-compliance-agent/actions/workflows/tests.yml)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A pre-submission checker for Saudi e-invoices (FATOORA, phase 2). It
validates UBL 2.1 XML against the rules ZATCA publishes, cites the official
page behind every finding, explains the problem, and repairs derived amounts
on a copy once a human approves.

> **Sources.** Every rule is generated from ZATCA's *Electronic Invoice XML
> Implementation Standard v1.2* and *Electronic Invoice Data Dictionary* (both
> dated 19 May 2023). Both files are stored in this repository with SHA-256
> checksums. See [docs/SOURCES.md](docs/SOURCES.md).

## ملخص بالعربي

أداة تفحص فاتورة إلكترونية بصيغة XML قبل رفعها لمنصة فاتورة، وتطبّق قواعد هيئة الزكاة والضريبة والجمارك كما هي منشورة في:

- **معيار تنفيذ الفاتورة الإلكترونية XML**، الإصدار 1.2 (19 مايو 2023)
- **قاموس بيانات الفاتورة الإلكترونية** (19 مايو 2023)

ماذا تقدّم:

- **التغطية:** تطبّق **180 قاعدة من أصل 181** قاعدة رسمية في القسم 13، بأرقامها الرسمية (مثل BR-KSA-40)، إضافة إلى مخطط UBL 2.1. قوائم الرموز ودرجة الخطورة مأخوذة من حزمة SDK الرسمية. القاعدة الباقية BR-KSA-CL-06 تنتظر قائمة رموز أسباب الرسوم (UNTDID 7161).
- **أنواع المستندات:** الفاتورة الضريبية، والمبسطة، والإشعار الدائن والمدين بنوعيهما، وفاتورة الدفعة المقدمة، والصادرات، والفواتير الملخصة. وتدعم فئات الضريبة S وZ وE وO مع رموز الإعفاء.
- **المصدر لكل ملاحظة:** نص القاعدة الرسمي، ورقم الصفحة في المعيار، ورابط الملف على موقع الهيئة، وصف قاموس البيانات المرتبط بها.
- **التصحيح:** تصحّح المبالغ المشتقة فقط (المجاميع والضريبة) على نسخة جديدة، وبعد موافقتك. لا تخمّن أي بيانات أساسية مثل الأسعار أو الكميات أو الهوية أو التواريخ.
- **سلسلة التجزئة:** تحسب تجزئة الفاتورة بالطريقة المذكورة في القاعدة BR-KSA-26، وتتحقق من ربط حقل PIH بالفاتورة السابقة.
- **التوقيع الرقمي ورمز QR:** تفحص الأداة توقيع XAdES ومحتوى رمز QR وفق **معيار تنفيذ ميزات الأمان** (الإصدار 1.2). في اختبار التوافق بشهادات اختبارية، اجتازت 6 عينات وقّعتها حزمة SDK فحوص التوقيع في الأداة. ومن 5 عينات وقّعها سكربت الاختبار في المشروع، وصلت عينتان إلى مرحلة فحص التوقيع في SDK واجتازتا التحقق. توقفت العينات الثلاث الأخرى عند قاعدة ضريبة السطر في النسخة المختبرة من SDK. [تفاصيل الاختبار](docs/SDK_COMPARISON.md)
- **المقارنة مع SDK:** شُغّل مدقّق الهيئة الرسمي على نماذج الأداة وعلى كل الأخطاء المتعمّدة، والنتائج موثّقة في `docs/SDK_COMPARISON.md`. حزمة SDK تبقى المرجع المعتمد.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 scripts/generate_samples.py          # writes samples/*.xml
python3 -m streamlit run app/streamlit_app.py
```

Command line:

```bash
python3 scripts/run_validation.py samples/with_errors/rm-seller-district__BR-KSA-09.xml
python3 scripts/run_agent.py samples/standard_invoice.xml --language ar
python3 scripts/run_correction.py samples/with_errors/wrong-bt115__BR-CO-16.xml --approve --output fixed.xml
python3 scripts/query_kb.py --query "الرقم الضريبي للبائع"
python3 scripts/verify_hash_chain.py data/synthetic/v2/chains/*.xml
```

## What is checked

| Area | Official rules |
| --- | --- |
| Syntax | UBL 2.1 Invoice XSD |
| Identity, type and dates | BR-02…05, BR-KSA-03/04/05/06/07/31/70, BR-KSA-F-01 |
| Seller and buyer | BR-06/08/09/10, BR-KSA-08/09/10/14/37/39/40/42/44/46/63/66/67/81 |
| Notes and references | BR-55, BR-KSA-17/56 |
| Lines | BR-16/21/22/24/25/26, BR-KSA-EN16931-07/11/12, BR-KSA-51/52/53 |
| Totals | BR-13/14/15, BR-CO-04/10…18, BR-45…48 |
| VAT categories | BR-S-06…10, BR-Z-01/05…09, BR-E-01/05…09, BR-O-01/08/09/13, BR-KSA-11/12/13/18/23/24/69/83, BR-KSA-CL-04 |
| Allowances and charges | BR-31/32/36/37/41/43, BR-KSA-19…22, BR-KSA-F-02, BR-KSA-EN16931-03/04/05 |
| Currencies and code lists | BR-53, BR-CL-03/04/05/14, BR-KSA-CL-01/02/03, BR-KSA-68, BR-KSA-EN16931-01/02/08/09 |
| Decimals and formats | BR-DEC-*, BR-KSA-DEC-*, BR-KSA-F-03/04/06 (Data Dictionary character limits) |
| Security artefacts | BR-KSA-26/27/28/29/30/33/34/60/61 |
| Cryptographic stamp and QR (Security Features Standard v1.2) | SFIS-STAMP-STRUCTURE/ALGORITHMS/INVOICE-DIGEST/PROPERTIES-DIGEST/SIGNATURE-VALUE/SIGNING-CERT, SFIS-QR-FORMAT/INVOICE-FIELDS/STAMP-FIELDS |
| Prepayment | BR-KSA-73…80/82, BR-KSA-F-05 |
| Supply period, summary, EDU/HEA | BR-KSA-15/25/35/36/49/71/72 |

The full list with page numbers and test cases is in
[docs/RULE_COVERAGE.md](docs/RULE_COVERAGE.md).

**Not executed (1):** BR-KSA-CL-06, which needs the UNTDID 7161 charge-reason list. Neither the standard nor the available SDK contains it.

The code lists for BR-CL-01, BR-CL-16, BR-CL-18 and BR-KSA-16, the answer to the BR-KSA-EN16931-06 conflict, and the error/warning severity of each rule were read from the official SDK Schematron (`scripts/extract_sdk_rules.py`).

**Not executed:** SFIS-STAMP-CHAIN (path validation to ZATCA's CA and revocation need ZATCA's CA certificates and network access). **Out of scope:** the clearance/reporting APIs.

## Results

`python3 scripts/run_evaluation.py` regenerates the data and writes
[evaluation/results/evaluation_v2.md](evaluation/results/evaluation_v2.md):

| Measure | Result |
| --- | --- |
| Conforming documents, all 15 scenarios × 3 seeds, passing every rule | 45 / 45 |
| Rule-targeted mutations whose target rule fired | 576 / 576 |
| Implemented rules with at least one negative test | 189 / 189 |
| Derivable errors corrected on a copy and re-validated clean | 63 / 63 |
| Non-derivable errors correctly refused auto-correction | 513 / 513 |
| PIH hash chain linked | 5 / 5 |

**Official SDK comparison** ([docs/SDK_COMPARISON.md](docs/SDK_COMPARISON.md)). The SDK used is jar 3.0.8 with rules dated 2021-08-19, which predates the standard. Across 183 mutations, wherever the SDK evaluated the rule (114 cases), it also rejected the document in 108 and named the same rule in 99. The remaining cases include documents accepted by the SDK, schema rejections, SDK crashes, and rules absent from this SDK version. The standard tax invoice, credit note, debit note, foreign-currency invoice and the invoice with a prepayment deduction all **pass the official SDK**.

These numbers are in-family: the data generator and the rules were written
from the same documents. They show each rule fires when broken and stays
silent otherwise. Agreement with ZATCA's own validator is measured separately
with the SDK comparison
([external_fixtures/zatca_sdk/README.md](external_fixtures/zatca_sdk/README.md)).

## Repository layout

```text
kb/sources/official/   ZATCA PDF + XLSX and their checksum manifest
kb/catalog/            catalog generated from them (rules, data dictionary, code lists)
src/validators/        rule engine; rules/ holds the 180 implementations
src/security/          BR-KSA-26 invoice hash
src/rag/               evidence retrieval over the catalog
src/corrections/       approval-gated recalculation of derived amounts
src/agent/             tool-based workflow and optional LLM wording
src/datasets/          invoice builder, scenarios, mutations
app/                   Streamlit interface
evaluation/            benchmark and SDK comparison
data/synthetic/v2/     generated benchmark (labels in data/ground_truth/v2)
samples/               one example per scenario + examples with errors
docs/                  SOURCES, WHAT_CHANGED, ARCHITECTURE, RULE_COVERAGE
```

## Tests

```bash
pip install -r requirements-build.txt        # pypdf + openpyxl for the catalog check
python3 scripts/build_official_catalog.py --check
python3 -m unittest discover -s tests -t .
python3 scripts/run_evaluation.py
```

## Disclaimer

Independent project, not affiliated with or endorsed by ZATCA. The
pre-submission checker does not submit invoices for clearance or reporting,
sign production invoices, or certify compliance. The separate interoperability
test script signs synthetic samples with SDK test credentials. The project does
not provide legal or tax advice. Acceptance by FATOORA is determined through
ZATCA's official processes.
