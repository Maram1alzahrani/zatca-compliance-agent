from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path

from src.datasets.builder import build_invoice, to_bytes
from src.datasets.scenarios import SCENARIOS
from src.validators import CheckStatus, validate_bytes

VALIDATION_DATE = date(2026, 11, 29)


def scenario_bytes(name: str = "standard_invoice", seed: int = 0) -> bytes:
    return to_bytes(build_invoice(SCENARIOS[name](seed)))


def failed_ids(payload: bytes) -> set[str]:
    report = validate_bytes(payload, validation_date=VALIDATION_DATE)
    return {c.rule_id for c in report.checks if c.status is CheckStatus.FAIL}


def write_temp(payload: bytes, directory: str | None = None, name: str = "invoice.xml") -> Path:
    folder = Path(directory or tempfile.mkdtemp())
    path = folder / name
    path.write_bytes(payload)
    return path
