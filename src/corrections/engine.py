"""Approval-gated, copy-only corrections for derived monetary values.

Only values that the XML Implementation Standard defines as a formula of
other values in the same invoice are recalculated (section 9 and the BR-CO,
BR-S/Z/E/O, BR-KSA-51/79/80 and BR-KSA-EN16931-11 rules). Primary business
inputs (quantities, prices, rates, identities, dates, parties) are never
inferred: findings on them always require a human.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from lxml import etree

from src.corrections.models import CorrectionDisposition, CorrectionPatch, CorrectionProposal, CorrectionRecommendation
from src.parsers import NS, parse_invoice
from src.security.qr import QrError, decode_tlv, encode_tlv
from src.validators import CheckStatus, ValidationReport
from src.validators.context import InvoiceContext, to_decimal


DERIVABLE_RULES = frozenset(
    {
        "BR-KSA-EN16931-11", "BR-CO-10", "BR-CO-11", "BR-CO-12", "BR-CO-13", "BR-CO-14", "BR-CO-15", "BR-CO-16", "BR-CO-17",
        "BR-S-08", "BR-S-09", "BR-Z-08", "BR-Z-09", "BR-E-08", "BR-E-09", "BR-O-08", "BR-O-09",
        "BR-KSA-51", "BR-KSA-79", "BR-KSA-80", "SFIS-QR-INVOICE-FIELDS",
    }
)
SAFE_DERIVED_RULES = DERIVABLE_RULES  # backwards-compatible name

MANUAL_ACTION = {
    "XSD": "Repair the XML structure in the originating system; no XML content is inferred.",
    "BR": "Provide the missing or corrected business value from the authoritative record.",
    "BR-KSA": "Correct the KSA-specific field from the authoritative record (identity, address, dates, type flags, references).",
    "BR-KSA-F": "Fix the field format in the originating system.",
    "BR-DEC": "Round the amount to two decimals in the originating system and re-derive totals.",
    "BR-KSA-DEC": "Fix the decimal precision or range in the originating system.",
    "BR-CL": "Use a code from the required code list.",
    "BR-KSA-CL": "Use a code or currency that satisfies the KSA code-list rule.",
    "SFIS-STAMP": "The cryptographic stamp is missing, invalid, or the invoice changed after signing. Correct the invoice in the issuing system (EGS) and re-sign it; a signed invoice is never edited here.",
    "SFIS-QR": "Regenerate the QR code in the issuing system from the final invoice and stamp.",
}


def _is_stamped(path: Path) -> bool:
    outcome = parse_invoice(path)
    if outcome.document is None:
        return False
    return bool(outcome.document.getroot().xpath(
        "ext:UBLExtensions//*[local-name()='Signature' and namespace-uri()='http://www.w3.org/2000/09/xmldsig#']",
        namespaces=NS,
    ))


class CorrectionSafetyError(ValueError):
    """Raised when a proposal cannot be built or applied without breaking a safety invariant."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _need(value: Decimal | None, label: str) -> Decimal:
    if value is None:
        raise CorrectionSafetyError(f"{label} is missing or not a decimal; it is a primary input and cannot be inferred.")
    return value


class _Planner:
    def __init__(self, root: etree._Element) -> None:
        self.c = InvoiceContext(root, validation_date=None)  # type: ignore[arg-type]
        self.patches: list[CorrectionPatch] = []

    def set(self, rule_id: str, field: str, xpath: str, value: Decimal, rationale: str) -> None:
        nodes = self.c.root.xpath(xpath, namespaces=NS)
        if len(nodes) != 1:
            raise CorrectionSafetyError(f"Target {field} is absent or not unique; insertion is not permitted.")
        old = (nodes[0].text or "").strip()
        new = format(q2(value), "f")
        if to_decimal(old) != q2(value):
            self.patches.append(CorrectionPatch(rule_id, field, xpath, old, new, rationale))

    def _qr(self, inclusive: Decimal, tax_total: Decimal) -> None:
        """Re-encode QR tags 1-5 from the invoice (Security Features Standard p.26); tags 6-9 are kept."""
        xpath = "cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject"
        nodes = self.c.root.xpath(xpath, namespaces=NS)
        if len(nodes) != 1:
            return
        old = (nodes[0].text or "").strip()
        try:
            fields = decode_tlv(old)
        except QrError:
            return
        seller = "cac:AccountingSupplierParty/cac:Party"
        fields.update(
            {
                1: (self.c.text(f"{seller}/cac:PartyLegalEntity/cbc:RegistrationName") or "").encode("utf-8"),
                2: (self.c.text(f"{seller}/cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID") or "").encode("utf-8"),
                4: format(q2(inclusive), "f").encode("ascii"),
                5: format(q2(tax_total), "f").encode("ascii"),
            }
        )
        new = encode_tlv(fields)
        if new != old:
            self.patches.append(
                CorrectionPatch("SFIS-QR-INVOICE-FIELDS", "qr", xpath, old, new, "QR tags 1-5 re-encoded from the corrected invoice values (Security Features Standard section 4.1).")
            )

    def plan(self) -> tuple[CorrectionPatch, ...]:
        c = self.c
        lines = c.lines()
        if not lines or not c.exists("cac:LegalMonetaryTotal"):
            raise CorrectionSafetyError("Lines and LegalMonetaryTotal are required for recalculation.")
        nets: list[Decimal] = []
        for index, line in enumerate(lines, start=1):
            path = f"cac:InvoiceLine[{index}]"
            if c.exists("cac:DocumentReference", line):
                nets.append(_need(c.amount("cbc:LineExtensionAmount", line), f"line {index} net amount"))
                continue
            quantity = _need(c.amount("cbc:InvoicedQuantity", line), f"line {index} quantity")
            price = _need(c.amount("cac:Price/cbc:PriceAmount", line), f"line {index} price")
            base = c.amount("cac:Price/cbc:BaseQuantity", line) or Decimal(1)
            if base <= 0:
                raise CorrectionSafetyError(f"line {index} base quantity must be positive.")
            charges = sum((_need(c.amount("cbc:Amount", n), "line charge") for n in c.line_charges(line)), Decimal(0))
            allowances = sum((_need(c.amount("cbc:Amount", n), "line allowance") for n in c.line_allowances(line)), Decimal(0))
            net = q2(q2(price / base * quantity) + charges - allowances)
            nets.append(net)
            self.set("BR-KSA-EN16931-11", f"lines[{index}].net_amount", f"{path}/cbc:LineExtensionAmount", net, "BT-131 = BT-129 x (BT-146 / BT-149) + BT-141 - BT-136 (section 9.3).")
            vat = c.amount("cac:TaxTotal/cbc:TaxAmount", line)
            if vat is not None and c.exists("cac:TaxTotal/cbc:RoundingAmount", line):
                self.set("BR-KSA-51", f"lines[{index}].amount_with_vat", f"{path}/cac:TaxTotal/cbc:RoundingAmount", net + vat, "KSA-12 = BT-131 + KSA-11 (BR-KSA-51).")

        lmt = "cac:LegalMonetaryTotal"
        line_total = q2(sum(nets, Decimal(0)))
        self.set("BR-CO-10", "totals.line_extension_amount", f"{lmt}/cbc:LineExtensionAmount", line_total, "BT-106 = Σ BT-131 (BR-CO-10).")
        allowances = [(_need(c.amount("cbc:Amount", n), "document allowance"), n) for n in c.doc_allowances()]
        charges = [(_need(c.amount("cbc:Amount", n), "document charge"), n) for n in c.doc_charges()]
        allowance_total = q2(sum((a for a, _ in allowances), Decimal(0)))
        charge_total = q2(sum((a for a, _ in charges), Decimal(0)))
        if c.exists(f"{lmt}/cbc:AllowanceTotalAmount"):
            self.set("BR-CO-11", "totals.allowance_total_amount", f"{lmt}/cbc:AllowanceTotalAmount", allowance_total, "BT-107 = Σ BT-92 (BR-CO-11).")
        elif allowances:
            raise CorrectionSafetyError("BT-107 is absent although document allowances exist; insertion is not permitted.")
        if c.exists(f"{lmt}/cbc:ChargeTotalAmount"):
            self.set("BR-CO-12", "totals.charge_total_amount", f"{lmt}/cbc:ChargeTotalAmount", charge_total, "BT-108 = Σ BT-99 (BR-CO-12).")
        elif charges:
            raise CorrectionSafetyError("BT-108 is absent although document charges exist; insertion is not permitted.")
        exclusive = q2(line_total - allowance_total + charge_total)
        self.set("BR-CO-13", "totals.tax_exclusive_amount", f"{lmt}/cbc:TaxExclusiveAmount", exclusive, "BT-109 = Σ BT-131 - BT-107 + BT-108 (BR-CO-13).")

        tax_total = Decimal(0)
        for index, node in enumerate(c.nodes("cac:TaxTotal[cac:TaxSubtotal]/cac:TaxSubtotal"), start=1):
            path = f"cac:TaxTotal[cac:TaxSubtotal]/cac:TaxSubtotal[{index}]"
            category = c.text("cac:TaxCategory/cbc:ID", node)
            rate = c.amount("cac:TaxCategory/cbc:Percent", node)
            if category not in {"S", "Z", "E", "O"}:
                raise CorrectionSafetyError(f"breakdown {index} has an unsupported VAT category.")
            match_rate = category == "S"
            taxable = Decimal(0)
            for line, net in zip(lines, nets):
                if c.text("cac:Item/cac:ClassifiedTaxCategory/cbc:ID", line) == category and (not match_rate or c.amount("cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", line) == rate):
                    taxable += net
            for amount, n in allowances:
                if c.text("cac:TaxCategory/cbc:ID", n) == category and (not match_rate or c.amount("cac:TaxCategory/cbc:Percent", n) == rate):
                    taxable -= amount
            for amount, n in charges:
                if c.text("cac:TaxCategory/cbc:ID", n) == category and (not match_rate or c.amount("cac:TaxCategory/cbc:Percent", n) == rate):
                    taxable += amount
            taxable = q2(taxable)
            self.set(f"BR-{category}-08", f"vat_breakdowns[{index}].taxable_amount", f"{path}/cbc:TaxableAmount", taxable, f"BT-116 for category {category} = Σ lines - allowances + charges of that category (BR-{category}-08).")
            if category == "S":
                tax = q2(taxable * _need(rate, f"breakdown {index} rate") / Decimal(100))
                rationale = "BT-117 = BT-116 x BT-119 / 100, rounded half-up (BR-S-09, BR-CO-17)."
            else:
                tax = Decimal(0)
                rationale = f"BT-117 must be 0 for category {category} (BR-{category}-09)."
            self.set(f"BR-{category}-09", f"vat_breakdowns[{index}].tax_amount", f"{path}/cbc:TaxAmount", tax, rationale)
            tax_total += tax
        tax_total = q2(tax_total)
        self.set("BR-CO-14", "totals.tax_amount", "cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount", tax_total, "BT-110 = Σ BT-117 (BR-CO-14).")
        inclusive = q2(exclusive + tax_total)
        self.set("BR-CO-15", "totals.tax_inclusive_amount", f"{lmt}/cbc:TaxInclusiveAmount", inclusive, "BT-112 = BT-109 + BT-110 (BR-CO-15).")

        prepaid = c.amount(f"{lmt}/cbc:PrepaidAmount") or Decimal(0)
        prepayment_sum = Decimal(0)
        has_prepayment_lines = False
        for index, line in enumerate(lines, start=1):
            for sub_index, node in enumerate(c.nodes("cac:TaxTotal/cac:TaxSubtotal", line), start=1):
                has_prepayment_lines = True
                taxable = _need(c.amount("cbc:TaxableAmount", node), "prepayment taxable amount")
                rate = _need(c.amount("cac:TaxCategory/cbc:Percent", node), "prepayment rate")
                tax = q2(taxable * rate / Decimal(100))
                self.set("BR-KSA-79", f"lines[{index}].prepayment_tax", f"cac:InvoiceLine[{index}]/cac:TaxTotal/cac:TaxSubtotal[{sub_index}]/cbc:TaxAmount", tax, "KSA-32 = KSA-31 x KSA-34 / 100 (BR-KSA-79).")
                prepayment_sum += taxable + tax
        if has_prepayment_lines and c.exists(f"{lmt}/cbc:PrepaidAmount"):
            prepaid = q2(prepayment_sum)
            self.set("BR-KSA-80", "totals.prepaid_amount", f"{lmt}/cbc:PrepaidAmount", prepaid, "BT-113 = Σ(KSA-31 + KSA-32) (BR-KSA-80).")
        self._qr(inclusive, tax_total)
        rounding = c.amount(f"{lmt}/cbc:PayableRoundingAmount") or Decimal(0)
        self.set("BR-CO-16", "totals.payable_amount", f"{lmt}/cbc:PayableAmount", inclusive - prepaid + rounding, "BT-115 = BT-112 - BT-113 + BT-114 (BR-CO-16).")
        return tuple(self.patches)


def _manual_action(family: str | None) -> str:
    return MANUAL_ACTION.get(family or "", "Review this finding against the cited official requirement and correct it at the source.")


class CorrectionEngine:
    """Build and apply source-bound patches without labels or an LLM."""

    def propose(self, invoice_path: Path, report: ValidationReport) -> CorrectionProposal:
        invoice_path = Path(invoice_path)
        source_hash = _sha256(invoice_path)
        failed = [check for check in report.checks if check.status is CheckStatus.FAIL]
        blocked = tuple(check.rule_id for check in failed if check.rule_id not in DERIVABLE_RULES)
        error = "At least one check could not run." if any(c.status is CheckStatus.NOT_RUN for c in report.checks) else None
        patches: tuple[CorrectionPatch, ...] = ()
        if failed and not blocked and error is None and _is_stamped(invoice_path):
            error = (
                "The invoice carries a cryptographic stamp. Changing any amount would invalidate the signature "
                "(Security Features Standard req. 12), so it must be corrected and re-signed in the issuing system."
            )
        if failed and not blocked and error is None:
            try:
                outcome = parse_invoice(invoice_path)
                if outcome.document is None:
                    raise CorrectionSafetyError("The XML must parse securely before correction.")
                patches = _Planner(outcome.document.getroot()).plan()
                if not patches:
                    error = "No derived value differs from its formula."
            except CorrectionSafetyError as exc:
                error = str(exc)
        eligible = bool(patches) and not blocked and error is None

        recommendations = []
        for check in failed:
            count = sum(1 for p in patches if p.rule_id == check.rule_id)
            if eligible and check.rule_id in DERIVABLE_RULES:
                recommendations.append(
                    CorrectionRecommendation(
                        check.rule_id,
                        CorrectionDisposition.AUTO_CALCULATED,
                        "Recalculate the derived amounts listed in the proposal on a copy after explicit approval.",
                        count,
                    )
                )
            else:
                action = _manual_action(check.family)
                if check.rule_id in DERIVABLE_RULES:
                    reason = error or "other findings on primary inputs must be fixed first"
                    action = f"Automatic recalculation is blocked: {reason}"
                recommendations.append(CorrectionRecommendation(check.rule_id, CorrectionDisposition.HUMAN_REQUIRED, action))

        payload = json.dumps(
            {"source_sha256": source_hash, "patches": [[p.rule_id, p.xpath, p.old_value, p.new_value] for p in patches]},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return CorrectionProposal(
            proposal_id=hashlib.sha256(payload).hexdigest()[:20],
            source_sha256=source_hash,
            eligible=eligible,
            requires_human_approval=True,
            patches=patches if eligible else (),
            recommendations=tuple(recommendations),
            blocked_by_rule_ids=blocked,
            safety_note=(
                "Only amounts that the standard defines as formulas of other values in the same invoice are recalculated. "
                "Primary inputs are never inferred, the original file is never modified, and approval is required."
            ),
        )

    def apply(self, invoice_path: Path, proposal: CorrectionProposal, output_path: Path) -> Path:
        invoice_path = Path(invoice_path).resolve()
        output_path = Path(output_path).resolve()
        if not proposal.eligible or not proposal.patches:
            raise CorrectionSafetyError("The proposal is not eligible for automatic application.")
        if invoice_path == output_path:
            raise CorrectionSafetyError("The corrected copy must not overwrite the original invoice.")
        if output_path.exists():
            raise CorrectionSafetyError("The corrected output path already exists.")
        if _sha256(invoice_path) != proposal.source_sha256:
            raise CorrectionSafetyError("The source invoice changed after the proposal was created.")
        outcome = parse_invoice(invoice_path)
        if outcome.document is None:
            raise CorrectionSafetyError("The XML could not be parsed for correction.")
        root = outcome.document.getroot()
        for patch in proposal.patches:
            nodes = root.xpath(patch.xpath, namespaces=NS)
            if len(nodes) != 1 or not isinstance(nodes[0], etree._Element):
                raise CorrectionSafetyError(f"Correction target is not unique: {patch.field}")
            if (nodes[0].text or "").strip() != patch.old_value:
                raise CorrectionSafetyError(f"Correction target changed after proposal: {patch.field}")
            nodes[0].text = patch.new_value
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(prefix=f".{output_path.name}.", suffix=".tmp", dir=output_path.parent, delete=False) as handle:
                temp_name = handle.name
                outcome.document.write(handle, encoding="utf-8", xml_declaration=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, output_path)
        finally:
            if temp_name and Path(temp_name).exists():
                Path(temp_name).unlink()
        if _sha256(invoice_path) != proposal.source_sha256:
            raise CorrectionSafetyError("Original invoice integrity changed unexpectedly.")
        return output_path


__all__ = ["CorrectionEngine", "CorrectionSafetyError", "DERIVABLE_RULES", "SAFE_DERIVED_RULES"]
