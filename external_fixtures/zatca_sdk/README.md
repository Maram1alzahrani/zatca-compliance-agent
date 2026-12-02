# Official ZATCA SDK comparison

The SDK is not redistributed here. Download it yourself from the ZATCA
Compliance and Enablement Toolbox (accept the terms on the page first):

https://zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/ComplianceEnablementToolbox/Pages/DownloadSDK.aspx

## What the SDK adds

* Official sample invoices (standard, simplified, credit and debit notes) to
  place in this folder as independently authored fixtures.
* The official Schematron files. They contain the payment-means (UNTDID 4461)
  and charge-reason (UNTDID 7161) code lists needed for the three rules marked
  `PENDING_CODE_LIST` in `src/validators/coverage.py`, the error/warning
  severity of every rule, and the answer to the BR-KSA-EN16931-06 conflict.
* The `fatoora` command-line validator used as the reference oracle.

## Run the comparison

`scripts/zatca_sdk_validate.sh` runs the SDK jar with a temporary config file,
so the SDK folder is never modified:

```bash
export ZATCA_SDK_HOME=~/Desktop/zatca-envoice-sdk-203
python3 scripts/extract_sdk_rules.py "$ZATCA_SDK_HOME"         # code lists + severities
python3 scripts/run_external_sdk_benchmark.py external_fixtures/zatca_sdk/generated \
  --sdk-command "bash scripts/zatca_sdk_validate.sh {invoice}" --validation-date 2026-11-29
python3 scripts/run_sdk_rule_comparison.py                     # every mutation, rule by rule
python3 scripts/run_sdk_signature_interop.py                   # signatures, both directions
```

Results and their interpretation: `docs/SDK_COMPARISON.md`. The
script runs it as an argument list (never through a shell), reads the
`GLOBAL VALIDATION RESULT`, collects every rule ID the SDK printed, and writes
`evaluation/results/external_sdk_benchmark.json` with rule-level differences
(`only_sdk`, `only_engine`). The SDK prints warnings too, so `only_sdk` can
contain warnings rather than errors.

Do not copy files from `data/synthetic/` here: that would not be an
independent test.
