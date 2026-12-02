#!/usr/bin/env python3
"""Regenerate the synthetic v2 benchmark and score the engine against it."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.pipeline import run  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=3)
    args = parser.parse_args()
    result = run(args.seeds)
    summary = {k: result[k] for k in ("implemented_rules", "rules_with_negative_tests")}
    summary["clean"] = result["clean_documents"]["passed"], result["clean_documents"]["total"]
    summary["target_recall"] = result["mutated_documents"]["target_recall"]
    summary["corrections"] = result["corrections"]
    summary["hash_chain_linked"] = result["hash_chain"]["all_linked"]
    print(json.dumps(summary, indent=2))
    ok = (
        result["mutated_documents"]["target_recall"] == 1.0
        and result["clean_documents"]["passed"] == result["clean_documents"]["total"]
        and result["hash_chain"]["all_linked"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
