"""Run UBL XSD validation and every implemented official rule."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

from lxml import etree

from src.parsers import parse_bytes
from src.validators import rules as _rules  # noqa: F401  (registers implementations)
from src.validators.catalog import all_rules, rule_source, sdk_severity, xsd_source
from src.validators.context import InvoiceContext
from src.validators.coverage import NOT_IMPLEMENTED
from src.validators.registry import REGISTRY
from src.validators.result import CheckResult, CheckStatus, Coverage, ValidationReport


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_XSD = ROOT / "resources" / "ubl21" / "xsd" / "maindoc" / "UBL-Invoice-2.1.xsd"
XSD_RULE_ID = "UBL-2.1-XSD"


@lru_cache(maxsize=4)
def _schema(path: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(path))


def _xsd_check(document, parse_error: str | None, xsd_path: Path) -> CheckResult:
    source = xsd_source()
    message = "The invoice must be well-formed XML that is valid against the UBL 2.1 Invoice schema."
    if document is None:
        return CheckResult(XSD_RULE_ID, CheckStatus.FAIL, message, (parse_error or "XML could not be parsed.",), "XSD", source=source)
    try:
        schema = _schema(str(xsd_path))
    except (etree.XMLSchemaParseError, etree.XMLSyntaxError, OSError) as exc:
        return CheckResult(XSD_RULE_ID, CheckStatus.NOT_RUN, message, (f"UBL XSD unavailable: {exc}",), "XSD", source=source)
    if schema.validate(document):
        return CheckResult(XSD_RULE_ID, CheckStatus.PASS, message, (), "XSD", source=source)
    errors = tuple(f"line {e.line}: {e.message}" for e in list(schema.error_log)[:25])
    return CheckResult(XSD_RULE_ID, CheckStatus.FAIL, message, errors, "XSD", source=source)


def implemented_rule_ids() -> tuple[str, ...]:
    order = list(all_rules())
    return tuple(rule_id for rule_id in order if rule_id in REGISTRY)


def validate_bytes(
    payload: bytes,
    *,
    validation_date: date,
    invoice_file: str = "<memory>",
    xsd_path: Path = DEFAULT_XSD,
) -> ValidationReport:
    catalog = all_rules()
    outcome = parse_bytes(payload)
    checks = [_xsd_check(outcome.document, outcome.error, xsd_path)]
    not_implemented = tuple({"rule_id": key, **value} for key, value in NOT_IMPLEMENTED.items())

    if outcome.invoice is None or outcome.document is None:
        for rule_id in implemented_rule_ids():
            checks.append(
                CheckResult(rule_id, CheckStatus.NOT_RUN, catalog[rule_id]["message"], ("The document could not be parsed as a UBL Invoice.",), catalog[rule_id]["family"], source=rule_source(rule_id))
            )
        return ValidationReport(invoice_file, None, False, tuple(checks), None, validation_date.isoformat(), not_implemented)

    context = InvoiceContext(outcome.document.getroot(), validation_date, payload.decode("utf-8", errors="replace"))
    for rule_id in implemented_rule_ids():
        implementation = REGISTRY[rule_id]
        entry = catalog[rule_id]
        common = dict(
            family=entry["family"],
            coverage=implementation.coverage,
            coverage_note=implementation.note,
            source=rule_source(rule_id),
            sdk_severity=sdk_severity(rule_id),
        )
        try:
            applicable = implementation.applies(context)
        except Exception as exc:  # pragma: no cover - defensive
            checks.append(CheckResult(rule_id, CheckStatus.NOT_RUN, entry["message"], (f"Applicability error: {type(exc).__name__}",), **common))
            continue
        if not applicable:
            checks.append(CheckResult(rule_id, CheckStatus.NOT_APPLICABLE, entry["message"], (), **common))
            continue
        try:
            problems = implementation.check(context)
        except Exception as exc:  # a rule bug must never hide other results
            checks.append(CheckResult(rule_id, CheckStatus.NOT_RUN, entry["message"], (f"Rule raised {type(exc).__name__}: {exc}",), **common))
            continue
        status = CheckStatus.FAIL if problems else CheckStatus.PASS
        checks.append(CheckResult(rule_id, status, entry["message"], tuple(problems), **common))

    passed = all(check.status in {CheckStatus.PASS, CheckStatus.NOT_APPLICABLE} for check in checks)
    return ValidationReport(
        invoice_file,
        outcome.invoice.invoice_number,
        passed,
        tuple(checks),
        context.profile(),
        validation_date.isoformat(),
        not_implemented,
    )


def validate_invoice(invoice_path: Path, *, validation_date: date, xsd_path: Path = DEFAULT_XSD) -> ValidationReport:
    path = Path(invoice_path)
    try:
        payload = path.read_bytes()
    except OSError as exc:
        payload = b""
        report = validate_bytes(payload, validation_date=validation_date, invoice_file=str(path), xsd_path=xsd_path)
        first = report.checks[0]
        checks = (CheckResult(first.rule_id, CheckStatus.FAIL, first.message, (str(exc),), "XSD", source=first.source),) + report.checks[1:]
        return ValidationReport(str(path), None, False, checks, None, validation_date.isoformat(), report.not_implemented)
    return validate_bytes(payload, validation_date=validation_date, invoice_file=str(path), xsd_path=xsd_path)


__all__ = ["DEFAULT_XSD", "XSD_RULE_ID", "Coverage", "implemented_rule_ids", "validate_bytes", "validate_invoice"]
