"""Read-only canonical summary of a UBL invoice.

The dataclasses preserve source text exactly; they never enforce rules, so an
invalid invoice remains representable and validators can report it.
"""

from __future__ import annotations

from dataclasses import dataclass, field


DecimalText = str


@dataclass(frozen=True, slots=True)
class InvoiceParty:
    name: str | None = None
    vat_number: str | None = None
    other_id: str | None = None
    other_id_scheme: str | None = None
    street: str | None = None
    building_number: str | None = None
    district: str | None = None
    city: str | None = None
    postal_code: str | None = None
    country_code: str | None = None


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    line_id: str | None = None
    quantity: DecimalText | None = None
    unit_code: str | None = None
    item_name: str | None = None
    net_price: DecimalText | None = None
    price_base_quantity: DecimalText | None = None
    net_amount: DecimalText | None = None
    vat_category_code: str | None = None
    vat_rate: DecimalText | None = None
    vat_amount: DecimalText | None = None
    amount_with_vat: DecimalText | None = None
    is_prepayment: bool = False


@dataclass(frozen=True, slots=True)
class VatBreakdown:
    category_code: str | None = None
    rate: DecimalText | None = None
    taxable_amount: DecimalText | None = None
    tax_amount: DecimalText | None = None
    exemption_reason_code: str | None = None
    exemption_reason: str | None = None


@dataclass(frozen=True, slots=True)
class InvoiceTotals:
    line_extension_amount: DecimalText | None = None
    allowance_total_amount: DecimalText | None = None
    charge_total_amount: DecimalText | None = None
    tax_exclusive_amount: DecimalText | None = None
    tax_amount: DecimalText | None = None
    tax_amount_in_tax_currency: DecimalText | None = None
    tax_inclusive_amount: DecimalText | None = None
    prepaid_amount: DecimalText | None = None
    payable_rounding_amount: DecimalText | None = None
    payable_amount: DecimalText | None = None


@dataclass(frozen=True, slots=True)
class CanonicalInvoice:
    schema_version: str = "2.0.0"
    profile_id: str | None = None
    invoice_number: str | None = None
    uuid: str | None = None
    issue_date: str | None = None
    issue_time: str | None = None
    invoice_type_code: str | None = None
    transaction_code: str | None = None
    document_currency_code: str | None = None
    tax_currency_code: str | None = None
    billing_reference: str | None = None
    invoice_counter: str | None = None
    supply_date: str | None = None
    seller: InvoiceParty | None = None
    buyer: InvoiceParty | None = None
    lines: tuple[InvoiceLine, ...] = field(default_factory=tuple)
    vat_breakdowns: tuple[VatBreakdown, ...] = field(default_factory=tuple)
    totals: InvoiceTotals | None = None
