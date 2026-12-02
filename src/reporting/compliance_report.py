from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


PASS_CONCLUSION = (
    "Passed every implemented rule of the ZATCA XML Implementation Standard v1.2 and Security Features "
    "Implementation Standard v1.2 that applies to this document."
)
FAIL_CONCLUSION = "One or more ZATCA rules require attention before submission."
DISCLAIMER = (
    "Independent pre-submission checker built from ZATCA's published XML Implementation Standard v1.2, "
    "Data Dictionary and Security Features Implementation Standard v1.2 (19 May 2023). It verifies the XAdES "
    "cryptographic stamp against the certificate it carries and checks the QR code content, but it does not "
    "validate the certificate chain to ZATCA's CA or its revocation status, does not call clearance or reporting "
    "APIs, is not affiliated with ZATCA, and does not provide legal or tax advice. The official ZATCA SDK and "
    "Fatoora portal remain the authoritative validators."
)


def _clean(value: Any, *, limit: int = 1000) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _status_value(value: Any) -> str:
    return str(getattr(value, "value", value))


def _display_basename(value: str) -> str:
    return _clean(value.replace("\\", "/").rsplit("/", 1)[-1], limit=255)


def _profile_text(profile: dict[str, Any] | None) -> str:
    if not profile:
        return "Not determined"
    parts = [profile.get("type_name") or profile.get("type_code") or "?", profile.get("subtype_name") or "?"]
    flags = [name for name in ("third_party", "nominal", "export", "summary", "self_billed") if profile.get(name)]
    text = f"{parts[0]} — {parts[1]} (code {profile.get('type_code')}, transaction {profile.get('transaction_code')})"
    return text + (f"; flags: {', '.join(flags)}" if flags else "")


def _counts_text(counts: dict[str, int] | None) -> str:
    if not counts:
        return "-"
    return ", ".join(f"{key} {value}" for key, value in counts.items())


def build_compliance_report(
    analysis: dict[str, Any],
    *,
    display_filename: str,
    correction: dict[str, Any] | None = None,
) -> dict[str, Any]:
    checks = analysis.get("checks", [])
    proposal = analysis.get("correction_proposal") or {}
    recommendations = {
        item["rule_id"]: item for item in proposal.get("recommendations", [])
    }
    issues = []
    for issue in analysis.get("issues", []):
        recommendation = recommendations.get(issue["rule_id"], {})
        issues.append(
            {
                "rule_id": issue["rule_id"],
                "severity": issue.get("official_severity") or issue.get("internal_severity"),
                "severity_authority": "ZATCA_SDK_SCHEMATRON" if issue.get("official_severity") else "INTERNAL",
                "issue": issue.get("issue"),
                "why_flagged": issue.get("why_flagged"),
                "applicable_requirement": issue.get("applicable_requirement"),
                "official_identifiers": issue.get("official_identifiers", []),
                "sources": issue.get("sources", []),
                "suggested_action": recommendation.get("suggested_action"),
                "correction_disposition": _status_value(recommendation.get("disposition")),
                "evidence_status": issue.get("evidence_status"),
            }
        )

    after_pass = None
    revalidation = None
    if correction and correction.get("comparison"):
        comparison = correction["comparison"]
        after_pass = bool(comparison["after_selected_checks_pass"])
        revalidation = {
            "status": _status_value(correction.get("status")),
            "approval_received": bool(correction.get("approval_received")),
            "after_selected_checks_pass": after_pass,
            "resolved_rule_ids": list(comparison.get("resolved_rule_ids", [])),
            "remaining_rule_ids": list(comparison.get("remaining_rule_ids", [])),
            "introduced_rule_ids": list(comparison.get("introduced_rule_ids", [])),
            "original_preserved": bool(correction.get("original_preserved")),
        }

    selected_pass = after_pass if after_pass is not None else bool(analysis.get("selected_checks_pass"))
    return {
        "report_schema_version": "2.0.0",
        "generated_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "invoice": {
            "display_filename": _display_basename(display_filename),
            "identifier": _clean(analysis.get("invoice_identifier"), limit=255) or None,
        },
        "scope": "UBL 2.1 XSD, the implemented rules of ZATCA XML Implementation Standard v1.2 (section 13), and the cryptographic stamp and QR requirements of the Security Features Implementation Standard v1.2.",
        "document_profile": analysis.get("profile"),
        "counts": analysis.get("counts"),
        "rules_not_executed": list(analysis.get("not_implemented", [])),
        "checks_performed": [
            {
                "rule_id": check["rule_id"],
                "status": _status_value(check["status"]),
                "message": check["message"],
                "details": check.get("details", []),
                "coverage": _status_value(check.get("coverage")),
                "page": (check.get("source") or {}).get("pdf_page"),
                "sdk_severity": check.get("sdk_severity"),
            }
            for check in checks
            if _status_value(check["status"]) != "NOT_APPLICABLE"
        ],
        "passed_rule_ids": [
            check["rule_id"] for check in checks if _status_value(check["status"]) == "PASS"
        ],
        "detected_issues": issues,
        "correction_proposal": proposal or None,
        "revalidation": revalidation,
        "selected_checks_pass": selected_pass,
        "conclusion": PASS_CONCLUSION if selected_pass else FAIL_CONCLUSION,
        "limitations": analysis.get("limitations", []),
        "disclaimer": DISCLAIMER,
    }


def render_report_markdown(report: dict[str, Any]) -> str:
    invoice = report["invoice"]
    lines = [
        "# ZATCA E-Invoicing Compliance Report",
        "",
        f"- Invoice file: `{_clean(invoice['display_filename'])}`",
        f"- Invoice identifier: `{_clean(invoice.get('identifier')) or 'Not available'}`",
        f"- Document: {_profile_text(report.get('document_profile'))}",
        f"- Result: **{'PASS' if report['selected_checks_pass'] else 'ATTENTION REQUIRED'}**",
        f"- Rule outcomes: {_counts_text(report.get('counts'))}",
        "",
        "## Applicable checks",
        "",
        "| Rule | Status | Requirement | Standard page |",
        "| --- | --- | --- | --- |",
    ]
    for check in report["checks_performed"]:
        lines.append(
            f"| {_clean(check['rule_id'])} | {_clean(check['status'])} | {_clean(check['message'], limit=220)} | {_clean(check.get('page')) or '-'} |"
        )
    lines.extend(["", "## Detected issues", ""])
    if not report["detected_issues"]:
        lines.append("No issues were detected by the implemented rules.")
    for issue in report["detected_issues"]:
        lines.extend(
            [
                f"### {_clean(issue['rule_id'])}",
                "",
                f"- Severity: {_clean(issue.get('severity')) or 'Not defined'} ({_clean(issue.get('severity_authority'))})",
                f"- Issue: {_clean(issue.get('issue'))}",
                f"- Why flagged: {_clean(issue.get('why_flagged'))}",
                f"- Requirement: {_clean(issue.get('applicable_requirement'))}",
                f"- Suggested action: {_clean(issue.get('suggested_action')) or 'Human review required'}",
                f"- Correction disposition: {_clean(issue.get('correction_disposition'))}",
                "- Official sources:",
            ]
        )
        for source in issue.get("sources", []):
            page = f", p.{_clean(source.get('pages'))}" if source.get("pages") else ""
            lines.append(
                f"  - [{_clean(source.get('title'))} {_clean(source.get('version'))}]({source.get('url')}) — {_clean(source.get('section'))}{page}"
            )
        lines.append("")
    lines.extend(["## Re-validation", ""])
    if report["revalidation"]:
        value = report["revalidation"]
        lines.extend(
            [
                f"- Status: {_clean(value['status'])}",
                f"- Original preserved: {'Yes' if value['original_preserved'] else 'No'}",
                f"- Resolved rules: {', '.join(value['resolved_rule_ids']) or 'None'}",
                f"- Remaining rules: {', '.join(value['remaining_rule_ids']) or 'None'}",
                f"- Introduced rules: {', '.join(value['introduced_rule_ids']) or 'None'}",
            ]
        )
    else:
        lines.append("No approved correction was applied in this analysis.")
    lines.extend(
        [
            "",
            "## Conclusion",
            "",
            report["conclusion"],
            "",
            "## Limitations and disclaimer",
            "",
            _clean(report["disclaimer"], limit=2000),
            "",
            "Rules not executed by this tool:",
            "",
        ]
    )
    for item in report.get("rules_not_executed", []):
        lines.append(f"- {_clean(item.get('rule_id'))} ({_clean(item.get('status'))}): {_clean(item.get('reason'), limit=400)}")
    lines.append("")
    return "\n".join(lines)
