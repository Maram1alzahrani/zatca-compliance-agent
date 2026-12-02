#!/usr/bin/env python3
"""Write one conforming sample XML per scenario to samples/ for manual testing."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.datasets.builder import build_invoice, to_bytes  # noqa: E402
from src.datasets.mutations import MUTATIONS, build_mutated  # noqa: E402
from src.datasets.scenarios import SCENARIOS  # noqa: E402

WITH_ERRORS = ("wrong-line-net", "rm-seller-district", "rm-supply-date", "z-wrong-reason", "bad-seller-vat", "wrong-bt115")


def main() -> int:
    out = PROJECT_ROOT / "samples"
    out.mkdir(exist_ok=True)
    for name, factory in SCENARIOS.items():
        (out / f"{name}.xml").write_bytes(to_bytes(build_invoice(factory(0))))
        print(out / f"{name}.xml")
    errors = out / "with_errors"
    errors.mkdir(exist_ok=True)
    for mutation in (m for m in MUTATIONS if m.mutation_id in WITH_ERRORS):
        path = errors / f"{mutation.mutation_id}__{mutation.target}.xml"
        path.write_bytes(to_bytes(build_mutated(mutation, 0)))
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
