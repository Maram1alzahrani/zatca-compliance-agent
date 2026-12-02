from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class CheckStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_RUN = "NOT_RUN"


class Coverage(str, Enum):
    FULL = "FULL"
    PARTIAL = "PARTIAL"


@dataclass(frozen=True, slots=True)
class RuleSource:
    source_id: str
    title: str
    version: str | None
    section: str | None
    pdf_page: int | str | None
    url: str


@dataclass(frozen=True, slots=True)
class CheckResult:
    rule_id: str
    status: CheckStatus
    message: str
    details: tuple[str, ...] = field(default_factory=tuple)
    family: str | None = None
    coverage: Coverage = Coverage.FULL
    coverage_note: str | None = None
    source: RuleSource | None = None
    sdk_severity: str | None = None


@dataclass(frozen=True, slots=True)
class DocumentProfile:
    type_code: str | None
    type_name: str | None
    transaction_code: str | None
    subtype: str | None
    subtype_name: str | None
    data_dictionary_column: str | None
    third_party: bool
    nominal: bool
    export: bool
    summary: bool
    self_billed: bool


@dataclass(frozen=True, slots=True)
class ValidationReport:
    invoice_file: str
    invoice_identifier: str | None
    selected_checks_pass: bool
    checks: tuple[CheckResult, ...]
    profile: DocumentProfile | None = None
    validation_date: str | None = None
    not_implemented: tuple[dict[str, str], ...] = field(default_factory=tuple)
    engine_version: str = "2.0.0"

    @property
    def failed(self) -> tuple[CheckResult, ...]:
        return tuple(check for check in self.checks if check.status is CheckStatus.FAIL)

    def counts(self) -> dict[str, int]:
        result = {status.value: 0 for status in CheckStatus}
        for check in self.checks:
            result[check.status.value] += 1
        return result

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["counts"] = self.counts()
        return value
