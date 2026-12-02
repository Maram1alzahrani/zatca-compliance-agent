#!/usr/bin/env python3
"""Run the official ZATCA SDK on every rule-targeted mutation and compare rule IDs.

For each mutation (seed 0) the target rule is known. The SDK's output is
scanned for rule IDs, and every case is classified:
  * AGREE              the SDK also reported the target rule ID
  * SDK_OTHER_RULE     the SDK failed the document but under different IDs
  * SDK_PASSED         the SDK accepted the document
  * NOT_IN_SDK         the target rule does not exist in this SDK's Schematron
  * SDK_STOPPED_AT_XSD the SDK rejected the XML schema and ran no business rules
  * SDK_CRASH          the SDK's Schematron raised an exception (SaxonApiException)
  * SDK_NO_RESULT      the SDK printed no verdict

Usage:
  ZATCA_SDK_HOME=~/Desktop/zatca-envoice-sdk-203 python3 scripts/run_sdk_rule_comparison.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.sdk_oracle import run_sdk_oracle  # noqa: E402
from src.datasets.builder import to_bytes  # noqa: E402
from src.datasets.mutations import MUTATIONS, build_mutated  # noqa: E402
from src.validators.catalog import sdk_rules  # noqa: E402

COMMAND = f"bash {PROJECT_ROOT / 'scripts' / 'zatca_sdk_validate.sh'} {{invoice}}"
OUT_DIR = PROJECT_ROOT / "external_fixtures" / "zatca_sdk" / "mutated"
RESULTS = PROJECT_ROOT / "evaluation" / "results"


def main() -> int:
    known = set(sdk_rules().get("rules", {}))
    if not known:
        raise SystemExit("Run scripts/extract_sdk_rules.py first.")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cases = []
    for mutation in MUTATIONS:
        path = OUT_DIR / f"{mutation.mutation_id}.xml"
        path.write_bytes(to_bytes(build_mutated(mutation, 0)))
        result = run_sdk_oracle(path, command_template=COMMAND, validation_date=date(2026, 11, 29), timeout_seconds=120)
        if mutation.target not in known and mutation.target != "UBL-2.1-XSD":
            outcome = "NOT_IN_SDK"
        elif mutation.target in result.sdk_rule_ids or (mutation.target == "UBL-2.1-XSD" and "[XSD] validation result : FAILED" in result.stdout):
            outcome = "AGREE"
        elif "[XSD] validation result : FAILED" in result.stdout:
            outcome = "SDK_STOPPED_AT_XSD"
        elif "SaxonApiException" in result.stdout + result.stderr:
            outcome = "SDK_CRASH"
        elif result.sdk_status == "NO_RESULT":
            outcome = "SDK_NO_RESULT"
        elif result.sdk_status == "PASSED":
            outcome = "SDK_PASSED"
        else:
            outcome = "SDK_OTHER_RULE"
        cases.append(
            {
                "mutation": mutation.mutation_id,
                "target": mutation.target,
                "description": mutation.description,
                "engine_flagged_target": mutation.target in result.failed_rule_ids,
                "sdk_status": result.sdk_status,
                "sdk_rule_ids": list(result.sdk_rule_ids),
                "outcome": outcome,
            }
        )
        print(f"{outcome:15s} {mutation.mutation_id:28s} {mutation.target:20s} sdk={','.join(result.sdk_rule_ids)[:80]}", flush=True)
    counts = Counter(case["outcome"] for case in cases)
    comparable = counts["AGREE"] + counts["SDK_OTHER_RULE"] + counts["SDK_PASSED"]  # cases where the SDK evaluated the target rule
    summary = {
        "sdk": sdk_rules().get("sdk_folder"),
        "sdk_jars": sdk_rules().get("sdk_jars"),
        "cases": len(cases),
        "outcomes": dict(counts),
        "engine_flagged_target": sum(case["engine_flagged_target"] for case in cases),
        "agreement_on_comparable": round(counts["AGREE"] / comparable, 4) if comparable else None,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "sdk_rule_comparison.json").write_text(json.dumps({"summary": summary, "cases": cases}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
