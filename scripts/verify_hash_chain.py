#!/usr/bin/env python3
"""Check that each invoice's PIH (KSA-13) equals the BR-KSA-26 hash of the invoice before it."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.pipeline import verify_chain  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("invoices", nargs="+", type=Path, help="Invoices in issue order (ICV ascending).")
    args = parser.parse_args()
    result = verify_chain(args.invoices)
    print(json.dumps(result, indent=2))
    return 0 if result["all_linked"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
