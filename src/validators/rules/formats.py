"""Decimals, code lists, formats and character limits."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from functools import lru_cache

import pycountry

from src.parsers import NS
from src.validators.catalog import code_lists, data_dictionary
from src.validators.context import InvoiceContext, decimal_places, to_decimal
from src.validators.registry import rule
from src.validators.result import Coverage


DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
TIME_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z?$")
MIME_PATTERN = re.compile(r"^[a-z]+/[a-z0-9][a-z0-9.+-]*$")
DOC_AC_FALSE = "cac:AllowanceCharge[cbc:ChargeIndicator='false']"
DOC_AC_TRUE = "cac:AllowanceCharge[cbc:ChargeIndicator='true']"
LINE_AC_FALSE = "cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='false']"
LINE_AC_TRUE = "cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='true']"
TOTALS = "cac:LegalMonetaryTotal"


@lru_cache(maxsize=1)
def iso_currencies() -> frozenset[str]:
    return frozenset(currency.alpha_3 for currency in pycountry.currencies)


@lru_cache(maxsize=1)
def iso_countries() -> frozenset[str]:
    return frozenset(country.alpha_2 for country in pycountry.countries)


def _max_two_decimals(c: InvoiceContext, path: str, label: str) -> list[str]:
    problems = []
    for value in c.texts(path):
        if value is None:
            continue
        if to_decimal(value) is None:
            problems.append(f"{label} {value!r} is not a decimal number.")
        elif decimal_places(value) > 2:
            problems.append(f"{label} {value!r} has more than two decimals.")
    return problems


DEC_RULES = {
    "BR-DEC-01": (f"{DOC_AC_FALSE}/cbc:Amount", "Document level allowance amount (BT-92)"),
    "BR-DEC-02": (f"{DOC_AC_FALSE}/cbc:BaseAmount", "Document level allowance base amount (BT-93)"),
    "BR-DEC-05": (f"{DOC_AC_TRUE}/cbc:Amount", "Document level charge amount (BT-99)"),
    "BR-DEC-06": (f"{DOC_AC_TRUE}/cbc:BaseAmount", "Document level charge base amount (BT-100)"),
    "BR-DEC-09": (f"{TOTALS}/cbc:LineExtensionAmount", "BT-106"),
    "BR-DEC-10": (f"{TOTALS}/cbc:AllowanceTotalAmount", "BT-107"),
    "BR-DEC-11": (f"{TOTALS}/cbc:ChargeTotalAmount", "BT-108"),
    "BR-DEC-12": (f"{TOTALS}/cbc:TaxExclusiveAmount", "BT-109"),
    "BR-DEC-13": ("cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount", "BT-110"),
    "BR-DEC-14": (f"{TOTALS}/cbc:TaxInclusiveAmount", "BT-112"),
    "BR-DEC-15": ("cac:TaxTotal[not(cac:TaxSubtotal)]/cbc:TaxAmount", "BT-111"),
    "BR-DEC-16": (f"{TOTALS}/cbc:PrepaidAmount", "BT-113"),
    "BR-DEC-17": (f"{TOTALS}/cbc:PayableRoundingAmount", "BT-114"),
    "BR-DEC-18": (f"{TOTALS}/cbc:PayableAmount", "BT-115"),
    "BR-DEC-19": ("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount", "BT-116"),
    "BR-DEC-20": ("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount", "BT-117"),
    "BR-DEC-23": ("cac:InvoiceLine/cbc:LineExtensionAmount", "BT-131"),
    "BR-DEC-24": (f"{LINE_AC_FALSE}/cbc:Amount", "BT-136"),
    "BR-DEC-25": (f"{LINE_AC_FALSE}/cbc:BaseAmount", "BT-137"),
    "BR-DEC-27": (f"{LINE_AC_TRUE}/cbc:Amount", "BT-141"),
    "BR-DEC-28": (f"{LINE_AC_TRUE}/cbc:BaseAmount", "BT-142"),
}


def _register_dec(rule_id: str, path: str, label: str) -> None:
    @rule(rule_id, applies=lambda c: c.exists(path))
    def _check(c):
        return _max_two_decimals(c, path, label)


for _rule_id, (_path, _label) in DEC_RULES.items():
    _register_dec(_rule_id, _path, _label)


def _percent_range(c: InvoiceContext, path: str, label: str) -> list[str]:
    problems = []
    for value in c.texts(path):
        if value is None:
            continue
        number = to_decimal(value)
        if number is None or "%" in value:
            problems.append(f"{label} {value!r} must be numeric without a % sign.")
        elif not (Decimal(0) <= number <= Decimal(100)) or decimal_places(value) > 2:
            problems.append(f"{label} {value!r} must be 0.00-100.00 with at most two decimals.")
    return problems


ALLOWANCE_PCT = ("cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:MultiplierFactorNumeric", "cac:InvoiceLine/cac:AllowanceCharge[cbc:ChargeIndicator='false']/cbc:MultiplierFactorNumeric")
VAT_RATES = (
    "cac:AllowanceCharge/cac:TaxCategory/cbc:Percent",
    "cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent",
    "cac:InvoiceLine/cac:Item/cac:ClassifiedTaxCategory/cbc:Percent",
    "cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent",
)


@rule("BR-KSA-DEC-01", applies=lambda c: any(c.exists(p) for p in ALLOWANCE_PCT))
def ksa_dec_01(c):
    return [p for path in ALLOWANCE_PCT for p in _percent_range(c, path, "allowance percentage")]


@rule("BR-KSA-DEC-02", applies=lambda c: any(c.exists(p) for p in VAT_RATES))
def ksa_dec_02(c):
    return [p for path in VAT_RATES for p in _percent_range(c, path, "VAT rate")]


@rule("BR-KSA-DEC-03", applies=lambda c: c.exists("cac:InvoiceLine/cac:TaxTotal/cbc:TaxAmount"))
def ksa_dec_03(c):
    return _max_two_decimals(c, "cac:InvoiceLine/cac:TaxTotal/cbc:TaxAmount", "line VAT amount (KSA-11)")


@rule("BR-KSA-DEC-04", applies=lambda c: c.exists("cac:InvoiceLine/cac:TaxTotal/cbc:RoundingAmount"))
def ksa_dec_04(c):
    return _max_two_decimals(c, "cac:InvoiceLine/cac:TaxTotal/cbc:RoundingAmount", "line amount with VAT (KSA-12)")


@rule("BR-KSA-DEC-06", applies=lambda c: c.exists("cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal"))
def ksa_dec_06(c):
    return _max_two_decimals(c, "cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount", "KSA-31") + _max_two_decimals(
        c, "cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount", "KSA-32"
    )


# ---------------------------------------------------------------- code lists
def _currency_attributes(c: InvoiceContext) -> list:
    return c.nodes(".//*[@currencyID]")


@rule("BR-CL-03", applies=lambda c: bool(_currency_attributes(c)))
def br_cl_03(c):
    codes = iso_currencies()
    return sorted({f"currencyID {n.get('currencyID')!r} is not an ISO 4217 alpha-3 code." for n in _currency_attributes(c) if n.get("currencyID") not in codes})


@rule("BR-KSA-CL-01", applies=lambda c: bool(_currency_attributes(c)))
def ksa_cl_01(c):
    return br_cl_03(c)


@rule("BR-CL-04", applies=lambda c: c.exists("cbc:DocumentCurrencyCode"))
def br_cl_04(c):
    value = c.text("cbc:DocumentCurrencyCode")
    return [] if value in iso_currencies() else [f"Invoice currency code {value!r} is not ISO 4217 alpha-3."]


@rule("BR-CL-05", applies=lambda c: c.exists("cbc:TaxCurrencyCode"))
def br_cl_05(c):
    value = c.text("cbc:TaxCurrencyCode")
    return [] if value in iso_currencies() else [f"Tax currency code {value!r} is not ISO 4217 alpha-3."]


@rule("BR-CL-14", applies=lambda c: c.exists(".//cac:Country/cbc:IdentificationCode"))
def br_cl_14(c):
    codes = iso_countries()
    return [f"Country code {value!r} is not ISO 3166-1 alpha-2." for value in c.texts(".//cac:Country/cbc:IdentificationCode") if value not in codes]


@rule("BR-KSA-CL-02", applies=lambda c: bool(_currency_attributes(c)) and c.exists("cbc:DocumentCurrencyCode"))
def ksa_cl_02(c):
    document_currency = c.text("cbc:DocumentCurrencyCode")
    bt111 = set(c.nodes("cac:TaxTotal[not(cac:TaxSubtotal)]/cbc:TaxAmount"))
    problems = []
    for node in _currency_attributes(c):
        if node in bt111:
            continue
        if node.get("currencyID") != document_currency:
            problems.append(f"{c.label(node)}: currencyID {node.get('currencyID')!r} != invoice currency {document_currency!r}.")
    return problems


@rule("BR-53", applies=lambda c: c.exists("cbc:TaxCurrencyCode"))
def br_53(c):
    tax_currency = c.text("cbc:TaxCurrencyCode")
    nodes = [n for n in c.nodes("cac:TaxTotal/cbc:TaxAmount") if n.get("currencyID") == tax_currency]
    return [] if nodes else [f"No TaxTotal/TaxAmount in tax currency {tax_currency!r} (BT-111) was found."]


@rule(
    "BR-KSA-CL-03",
    applies=lambda c: c.exists(".//cbc:EmbeddedDocumentBinaryObject"),
    coverage=Coverage.PARTIAL,
    note="The standard references a subset of the IANA list without enumerating it; only media-type syntax and presence of mimeCode are checked.",
)
def ksa_cl_03(c):
    problems = []
    for node in c.nodes(".//cbc:EmbeddedDocumentBinaryObject"):
        mime = node.get("mimeCode")
        if not mime or not MIME_PATTERN.fullmatch(mime):
            problems.append(f"{c.label(node)}: mimeCode {mime!r} is not a valid IANA media type.")
    return problems


# ---------------------------------------------------------------- EN16931 adaptations
@rule("BR-KSA-EN16931-01")
def ksa_en_01(c):
    value = c.text("cbc:ProfileID")
    expected = next(iter(code_lists()["profile_id"]["values"]))
    return [] if value == expected else [f"Business process (BT-23, cbc:ProfileID) is {value!r}; must be {expected!r}."]


@rule("BR-KSA-EN16931-02", applies=lambda c: c.exists("cbc:TaxCurrencyCode"))
def ksa_en_02(c):
    value = c.text("cbc:TaxCurrencyCode")
    return [] if value == "SAR" else [f"VAT accounting currency (BT-6) is {value!r}; must be 'SAR'."]


@rule("BR-KSA-EN16931-08")
def ksa_en_08(c):
    count = len(c.nodes("cac:TaxTotal[cac:TaxSubtotal]"))
    return [] if count == 1 else [f"Exactly one TaxTotal with TaxSubtotal is required; found {count}."]


@rule("BR-KSA-EN16931-09", applies=lambda c: c.exists("cbc:TaxCurrencyCode"))
def ksa_en_09(c):
    count = len(c.nodes("cac:TaxTotal[not(cac:TaxSubtotal)]"))
    return [] if count == 1 else [f"Exactly one TaxTotal without TaxSubtotal is required when TaxCurrencyCode is given; found {count}."]


# ---------------------------------------------------------------- formats
DATE_PATHS = (
    "cbc:IssueDate",
    "cbc:DueDate",
    "cac:BillingReference/cac:InvoiceDocumentReference/cbc:IssueDate",
    "cac:Delivery/cbc:ActualDeliveryDate",
    "cac:Delivery/cbc:LatestDeliveryDate",
    "cac:InvoiceLine/cac:DocumentReference/cbc:IssueDate",
)


@rule("BR-KSA-F-01", applies=lambda c: any(c.exists(p) for p in DATE_PATHS))
def ksa_f_01(c):
    problems = []
    for path in DATE_PATHS:
        for value in c.texts(path):
            if value is None:
                continue
            valid = bool(DATE_PATTERN.fullmatch(value))
            if valid:
                try:
                    date.fromisoformat(value)
                except ValueError:
                    valid = False
            if not valid:
                problems.append(f"{path} {value!r} is not a valid YYYY-MM-DD date.")
    return problems


UBL_NAMESPACES = {NS["ubl"], NS["cac"], NS["cbc"]}


@rule(
    "BR-KSA-F-03",
    coverage=Coverage.PARTIAL,
    note="Applied to UBL (ubl/cac/cbc) elements. Elements inside the XAdES/XMLDSig signature block are excluded, because the signature format uses empty elements that carry only attributes.",
)
def ksa_f_03(c):
    problems = []
    for node in c.root.iter():
        if not isinstance(node.tag, str):
            continue
        namespace = node.tag[1:].split("}")[0] if node.tag.startswith("{") else ""
        if namespace not in UBL_NAMESPACES:
            continue
        if any(ancestor.tag == f"{{{NS['ext']}}}UBLExtensions" for ancestor in node.iterancestors()):
            continue
        if len(node) == 0 and not (node.text or "").strip():
            problems.append(f"Empty element {c.label(node)}.")
    return problems


POSITIVE_PATHS = (
    "cac:AllowanceCharge/cbc:Amount",
    "cac:AllowanceCharge/cbc:BaseAmount",
    "cac:TaxTotal/cbc:TaxAmount",
    "cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount",
    "cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount",
    f"{TOTALS}/cbc:LineExtensionAmount",
    f"{TOTALS}/cbc:TaxExclusiveAmount",
    f"{TOTALS}/cbc:TaxInclusiveAmount",
    f"{TOTALS}/cbc:AllowanceTotalAmount",
    f"{TOTALS}/cbc:ChargeTotalAmount",
    f"{TOTALS}/cbc:PrepaidAmount",
    "cac:InvoiceLine/cbc:LineExtensionAmount",
    "cac:InvoiceLine/cac:AllowanceCharge/cbc:Amount",
    "cac:InvoiceLine/cac:AllowanceCharge/cbc:BaseAmount",
    "cac:InvoiceLine/cac:TaxTotal/cbc:TaxAmount",
    "cac:InvoiceLine/cac:TaxTotal/cbc:RoundingAmount",
    "cac:InvoiceLine/cac:Price/cbc:PriceAmount",
    "cac:InvoiceLine/cac:Price/cac:AllowanceCharge/cbc:Amount",
    "cac:InvoiceLine/cac:Price/cac:AllowanceCharge/cbc:BaseAmount",
    "cac:InvoiceLine/cbc:InvoicedQuantity",
    "cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount",
    "cac:InvoiceLine/cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount",
)


@rule(
    "BR-KSA-F-04",
    coverage=Coverage.FULL,
    note="'Positive' is applied as not negative (>= 0): BR-KSA-82 requires prepayment lines to carry zero amounts, so zero must be accepted.",
)
def ksa_f_04(c):
    problems = []
    for path in POSITIVE_PATHS:
        for value in c.texts(path):
            number = to_decimal(value)
            if value is not None and (number is None or number < 0):
                problems.append(f"{path} {value!r} must be a non-negative number.")
    return problems


@rule("BR-KSA-F-05", applies=lambda c: c.exists("cac:InvoiceLine/cac:DocumentReference/cbc:IssueTime"))
def ksa_f_05(c):
    return [
        f"Prepayment issue time (KSA-29) {value!r} is not hh:mm:ss or hh:mm:ssZ."
        for value in c.texts("cac:InvoiceLine/cac:DocumentReference/cbc:IssueTime")
        if value is None or not TIME_PATTERN.fullmatch(value)
    ]


def dd_path_to_xpath(ubl_path: str) -> str | None:
    """Translate a Data Dictionary UBL path into a relative XPath."""
    path = ubl_path.replace(" ", " ")
    predicate = ""
    match = re.search(r'With cbc:ChargeIndicator\s*=\s*"?(true|false)"?', path, re.IGNORECASE)
    if match:
        predicate = f"[cbc:ChargeIndicator='{match.group(1).lower()}']"
        path = path[: match.start()]
    if " where " in path or "In the UBL extension" in path:
        return None
    path = re.sub(r"\s*/\s*", "/", path.strip())
    path = re.sub(r"\s*@\s*", "/@", path)
    path = path.replace("AdditionalDocumentReferene", "AdditionalDocumentReference")
    if not re.fullmatch(r"(?:(?:cac|cbc):[A-Za-z]+/)*(?:cac|cbc):[A-Za-z]+(?:/@[A-Za-z]+)?", path):
        return None
    if predicate:
        parts = path.split("/")
        for index, part in enumerate(parts):
            if part == "cac:AllowanceCharge":
                parts[index] = part + predicate
        path = "/".join(parts)
    return path


@lru_cache(maxsize=1)
def character_limits() -> tuple[tuple[str, str, int | None, int | None, int | None], ...]:
    limits = []
    for term in data_dictionary():
        if term["max_chars"] is None and not term["min_chars_standard"] and not term["min_chars_simplified"]:
            continue
        xpath = dd_path_to_xpath(term["ubl_path"])
        if xpath is None:
            continue
        label = f"{term['name']} ({term['term_id']}, Data Dictionary row {term['row']})"
        limits.append((xpath, label, term["min_chars_standard"], term["min_chars_simplified"], term["max_chars"]))
    return tuple(limits)


@rule(
    "BR-KSA-F-06",
    note="Limits are read from the official Data Dictionary (kb/catalog/data_dictionary.json, 'Field character limits' columns) and applied to every present value.",
)
def ksa_f_06(c):
    problems = []
    for xpath, label, min_standard, min_simplified, maximum in character_limits():
        minimum = min_simplified if c.is_simplified else min_standard
        for value in c.texts(xpath):
            length = len(value or "")
            if value is None:
                continue
            if maximum is not None and length > maximum:
                problems.append(f"{label}: {length} characters exceeds the maximum of {maximum}.")
            if minimum and length < minimum:
                problems.append(f"{label}: {length} characters is below the minimum of {minimum}.")
    return problems


# ---------------------------------------------------------------- code lists read from the SDK Schematron
SDK_NOTE = "Code values read from the official ZATCA SDK Schematron (kb/catalog/sdk_rules.json); the published standard only names the list."


@rule("BR-CL-01", applies=lambda c: c.exists("cbc:InvoiceTypeCode"), note=SDK_NOTE)
def br_cl_01(c):
    allowed = set(code_lists()["untdid_1001_invoice"]["values"])
    value = c.text("cbc:InvoiceTypeCode")
    return [] if value in allowed else [f"Invoice type code {value!r} is not in the UNTDID 1001 invoice code list."]


@rule("BR-CL-16", applies=lambda c: c.exists("cac:PaymentMeans/cbc:PaymentMeansCode"), note=SDK_NOTE)
def br_cl_16(c):
    allowed = set(code_lists()["uncl_4461_payment_means"]["values"])
    return [f"Payment means code {v!r} is not in UNCL4461." for v in c.texts("cac:PaymentMeans/cbc:PaymentMeansCode") if v not in allowed]


@rule("BR-CL-18", note=SDK_NOTE)
def br_cl_18(c):
    allowed = set(code_lists()["uncl_5305_tax_category"]["values"])
    paths = (
        "cac:AllowanceCharge/cac:TaxCategory/cbc:ID",
        "cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID",
        "cac:InvoiceLine/cac:Item/cac:ClassifiedTaxCategory/cbc:ID",
    )
    return [f"{p}: tax category {v!r} is not in UNCL5305." for p in paths for v in c.texts(p) if v not in allowed]


@rule(
    "BR-KSA-16",
    applies=lambda c: c.exists("cac:PaymentMeans/cbc:PaymentMeansCode"),
    note="The KSA subset (10, 30, 42, 48, 1) is taken from the official SDK Schematron; the standard (p.52) names the subset without listing it.",
)
def ksa_16(c):
    allowed = code_lists()["ksa_payment_means"]["values"]
    return [f"Payment means code {v!r} is not one of {', '.join(allowed)}." for v in c.texts("cac:PaymentMeans/cbc:PaymentMeansCode") if v not in allowed]


@rule(
    "BR-KSA-EN16931-06",
    applies=lambda c: c.exists("cac:InvoiceLine/cac:Price/cac:AllowanceCharge"),
    note="The standard's rule text (p.67) and its worked example (p.17) disagree; the official SDK Schematron settles it: only 'false' (a price allowance) is allowed.",
)
def ksa_en_06(c):
    return [
        f"{c.line_name(line)}: price-level ChargeIndicator is {c.text('cbc:ChargeIndicator', node)!r}; only 'false' is allowed."
        for line in c.lines()
        for node in c.nodes("cac:Price/cac:AllowanceCharge", line)
        if c.text("cbc:ChargeIndicator", node) != "false"
    ]
