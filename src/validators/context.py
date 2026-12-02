"""Evaluation context shared by all rule implementations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from lxml import etree

from src.parsers import NS
from src.validators.catalog import code_lists
from src.validators.result import DocumentProfile


TWO_PLACES = Decimal("0.01")
TRANSACTION_PATTERN = re.compile(r"^0[12][01]{5}$")


def money(value: Decimal) -> Decimal:
    """Half-up rounding to two decimals (standard section 10, p.29)."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def to_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(value.strip())
    except (InvalidOperation, ValueError, AttributeError):
        return None
    return result if result.is_finite() else None


def decimal_places(value: str) -> int:
    text = value.strip()
    if "." not in text:
        return 0
    return len(text.split(".", 1)[1])


class InvoiceContext:
    def __init__(self, root: etree._Element, validation_date: date, raw: str | None = None) -> None:
        self.root = root
        self.raw = raw if raw is not None else etree.tostring(root, encoding="unicode")
        self.validation_date = validation_date
        self.type_code = self.text("cbc:InvoiceTypeCode")
        self.transaction_code = self.text("cbc:InvoiceTypeCode/@name")
        code = self.transaction_code or ""
        self.subtype = code[:2] if len(code) >= 2 and code[:2] in {"01", "02"} else None

        def flag(position: int) -> bool:
            return len(code) >= position and code[position - 1] == "1"

        self.third_party = flag(3)
        self.nominal = flag(4)
        self.export = flag(5)
        self.summary = flag(6)
        self.self_billed = flag(7)

    # ---- XPath helpers -------------------------------------------------
    def nodes(self, path: str, node: etree._Element | None = None) -> list:
        return (node if node is not None else self.root).xpath(path, namespaces=NS)

    def text(self, path: str, node: etree._Element | None = None) -> str | None:
        values = self.nodes(path, node)
        if not values:
            return None
        value = values[0]
        if isinstance(value, etree._Element):
            value = value.text
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped or None

    def texts(self, path: str, node: etree._Element | None = None) -> list[str | None]:
        out = []
        for value in self.nodes(path, node):
            if isinstance(value, etree._Element):
                value = value.text
            stripped = None if value is None else str(value).strip() or None
            out.append(stripped)
        return out

    def amount(self, path: str, node: etree._Element | None = None) -> Decimal | None:
        return to_decimal(self.text(path, node))

    def exists(self, path: str, node: etree._Element | None = None) -> bool:
        return bool(self.nodes(path, node))

    @staticmethod
    def label(node: etree._Element) -> str:
        return node.getroottree().getpath(node)

    # ---- document profile ---------------------------------------------
    @property
    def is_standard(self) -> bool:
        return self.subtype == "01"

    @property
    def is_simplified(self) -> bool:
        return self.subtype == "02"

    @property
    def is_note(self) -> bool:
        return self.type_code in {"381", "383"}

    @property
    def data_dictionary_column(self) -> str | None:
        if self.subtype is None:
            return None
        prefix = "tax" if self.is_standard else "simplified"
        kind = {"381": "credit_note", "383": "debit_note"}.get(self.type_code or "", "invoice")
        return f"{prefix}_{kind}"

    def profile(self) -> DocumentProfile:
        types = code_lists()["invoice_type_codes"]["values"]
        subtypes = code_lists()["invoice_subtypes"]["values"]
        return DocumentProfile(
            type_code=self.type_code,
            type_name=types.get(self.type_code or ""),
            transaction_code=self.transaction_code,
            subtype=self.subtype,
            subtype_name=subtypes.get(self.subtype or ""),
            data_dictionary_column=self.data_dictionary_column,
            third_party=self.third_party,
            nominal=self.nominal,
            export=self.export,
            summary=self.summary,
            self_billed=self.self_billed,
        )

    # ---- frequently used node sets --------------------------------------
    def lines(self) -> list[etree._Element]:
        return self.nodes("cac:InvoiceLine")

    def regular_lines(self) -> list[etree._Element]:
        return [line for line in self.lines() if not self.exists("cac:DocumentReference", line)]

    def prepayment_lines(self) -> list[etree._Element]:
        return [line for line in self.lines() if self.exists("cac:DocumentReference", line)]

    def doc_allowances(self) -> list[etree._Element]:
        return [n for n in self.nodes("cac:AllowanceCharge") if (self.text("cbc:ChargeIndicator", n) or "").lower() == "false"]

    def doc_charges(self) -> list[etree._Element]:
        return [n for n in self.nodes("cac:AllowanceCharge") if (self.text("cbc:ChargeIndicator", n) or "").lower() == "true"]

    def line_allowances(self, line: etree._Element) -> list[etree._Element]:
        return [n for n in self.nodes("cac:AllowanceCharge", line) if (self.text("cbc:ChargeIndicator", n) or "").lower() == "false"]

    def line_charges(self, line: etree._Element) -> list[etree._Element]:
        return [n for n in self.nodes("cac:AllowanceCharge", line) if (self.text("cbc:ChargeIndicator", n) or "").lower() == "true"]

    def subtotals(self) -> list[etree._Element]:
        return self.nodes("cac:TaxTotal/cac:TaxSubtotal")

    def exemption_codes(self) -> set[str]:
        return {code for code in self.texts("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReasonCode") if code}

    def stamp_present(self) -> bool:
        return self.exists("ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/sig:UBLDocumentSignatures")

    def line_name(self, line: etree._Element) -> str:
        return f"line {self.text('cbc:ID', line) or '?'}"
