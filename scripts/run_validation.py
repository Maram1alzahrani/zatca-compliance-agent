#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.validators import validate_invoice


def main() -> None:
    parser = argparse.ArgumentParser(description="Run UBL 2.1 XSD and every implemented ZATCA rule on one invoice.")
    parser.add_argument("invoice", type=Path)
    parser.add_argument("--validation-date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--all", action="store_true", help="Include PASS and NOT_APPLICABLE results in the output.")
    args = parser.parse_args()
    report = validate_invoice(args.invoice, validation_date=args.validation_date)
    payload = report.to_dict()
    if not args.all:
        payload["checks"] = [c for c in payload["checks"] if c["status"] in {"FAIL", "NOT_RUN"}]
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    raise SystemExit(0 if report.selected_checks_pass else 1)


if __name__ == "__main__":
    main()
