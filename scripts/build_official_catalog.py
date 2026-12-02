"""Build the machine-readable official catalog from the ZATCA source documents.

Inputs (verified by SHA-256 against kb/sources/official/MANIFEST.json):
  * Electronic Invoice XML Implementation Standard v1.2 (PDF, 19 May 2023)
  * Electronic Invoice Data Dictionary (XLSX, 19 May 2023)

Outputs:
  * kb/catalog/official_rules.json   every rule in section 13 with section and PDF page
  * kb/catalog/data_dictionary.json  every business term with UBL path, cardinality,
                                     per-document KSA status and character limits

Nothing in the outputs is hand-written except MESSAGE_OVERRIDES, which only
restores word order for rows whose two-column PDF layout interleaves the
message with the context column. Each override was checked against the PDF.

Requires the build extras: pip install -r requirements-build.txt
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "kb" / "sources" / "official"
CATALOG = ROOT / "kb" / "catalog"

DOC_TYPES = (
    "tax_invoice",
    "tax_debit_note",
    "tax_credit_note",
    "simplified_invoice",
    "simplified_debit_note",
    "simplified_credit_note",
)

# Rule families as named by section 13 of the standard.
FAMILY_BY_SECTION = {
    "13.2.1": "BR", "13.2.2": "BR-CO", "13.2.3": "BR-S", "13.2.4": "BR-Z",
    "13.2.5": "BR-E", "13.2.6": "BR-O", "13.2.7": "BR-CL", "13.2.8": "BR-DEC",
    "13.3.1": "BR-KSA", "13.3.2": "BR-KSA-DEC", "13.3.3": "BR-KSA-CL",
    "13.3.4": "BR-KSA-EN16931", "13.3.5": "BR-KSA-F",
}

# Rows where pypdf interleaves the message with the "Target / context" column.
MESSAGE_OVERRIDES = {
    "BR-53": "If the VAT accounting currency code (BT-6) is present, then the Invoice total VAT amount in accounting currency (BT-111) shall be provided.",
    "BR-CO-16": "Amount due for payment (BT-115) = Invoice total amount with VAT (BT-112) - Pre-Paid amount (BT-113) + Rounding amount (BT-114).",
    "BR-S-09": "The VAT category tax amount (BT-117) in a VAT breakdown (BG-23) where VAT category code (BT-118) is \"Standard rated\" shall equal the VAT category taxable amount (BT-116) multiplied by the VAT category rate (BT-119) / 100), rounded to two decimals.",
    "BR-E-05": "In an Invoice line (BG-25) where the Invoiced item VAT category code (BT-151) is \"Exempt from VAT\", the Invoiced item VAT rate (BT-152) shall be 0 (zero).",
    "BR-KSA-14": "The buyer identification (BT-46), required only if buyer is not VAT registered, then the buyer identification (BT-46) must be provided with one of the scheme IDs (BT-46-1) (TIN, CRN, MOM, MLS, 700, SAG, NAT, GCC, IQA, PAS, OTH) and must contain only alphanumeric characters.",
    "BR-KSA-60": "Cryptographic stamp (KSA-15) must exist in simplified tax invoices and associated credit notes and debit notes (KSA-2, position 1 and 2 = 02).",
    "BR-KSA-75": "If Prepayment Document Type code (KSA-30) is provided in an Invoice Line, then the following fields must be provided: Prepayment VAT category Taxable Amount (KSA-31), Prepayment VAT Category Tax Amount (KSA-32), Prepayment VAT Category Code (KSA-33) and Prepayment VAT rate (KSA-34).",
    "BR-KSA-77": "An Invoice line (BG-25) where the Prepayment VAT category code (KSA-33) is \"Exempt from VAT\" the Prepayment VAT rate (KSA-34) shall be 0 (zero).",
    "BR-KSA-DEC-02": "The VAT rates (BT-96, BT-103, BT-119, BT-152, KSA-34) must be from 0.00 to 100.00, with maximum two decimals. Only numerals are accepted, the percentage symbol (%) is not allowed.",
    "BR-KSA-F-03": "Document MUST not contain empty elements.",
    "BR-KSA-82": "An Invoice line (BG-25) where Prepayment Document Type Code (KSA-30) is provided, then Item net price (BT-146); Invoice line allowance amount (BT-136); Invoice line charge amount (BT-141); Item line net amount (BT-131); line VAT amount (KSA-11); and line amount with VAT (KSA-12) for that line shall be 0 (Zero), if exist.",
}

# The message column ends where the context/usage columns start.
CONTEXT_START = re.compile(
    r"\s(?:"
    r"/\s?ubl:Invoice|ubl:Invoice\s|ubl-\s?invoice:|//cac:|/ubl:|"
    r"(?:Invoice|Seller|Customer|Document totals|VAT breakdown|Invoice line|Item informatio\s?n|Price details|"
    r"Payment instructions|Preceding invoice reference|Document level (?:allowances|charges)|"
    r"Invoice line (?:allowances|charges)|Seller postal address)\s+(?:/|ubl:|cac:|cbc:)|"
    r"cac:[A-Z]|cbc:[A-Z]|cbccbc:"
    r")"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest() -> dict:
    manifest = json.loads((OFFICIAL / "MANIFEST.json").read_text(encoding="utf-8"))
    for item in manifest["documents"]:
        path = OFFICIAL / item["file"]
        actual = sha256(path)
        if actual != item["sha256"]:
            raise SystemExit(f"Checksum mismatch for {item['file']}: {actual}")
    return manifest


def clean_message(rule_id: str, raw: str) -> str:
    if rule_id in MESSAGE_OVERRIDES:
        return MESSAGE_OVERRIDES[rule_id]
    text = " ".join(raw.split())
    match = CONTEXT_START.search(" " + text)
    message = text[: match.start() - 1] if match and match.start() > 25 else text
    message = re.sub(r"\(BT-\s+(\d+)\)", r"(BT-\1)", message)
    message = re.sub(r"\(KSA-\s+(\d+)\)", r"(KSA-\1)", message)
    message = re.sub(r"\(BG-\s+(\d+)\)", r"(BG-\1)", message)
    return message.strip()


def extract_rules(pdf_path: Path, source_id: str) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    rules: list[dict] = []
    current: dict | None = None
    section = None
    for page_number, page in enumerate(reader.pages, start=1):
        if page_number < 35 or page_number > 70:
            continue
        text = page.extract_text() or ""
        # Rule IDs in the narrow KSA tables wrap after a hyphen ("BR-KSA-DEC-\n01").
        text = re.sub(r"(BR-[A-Z0-9-]*-)\s*\n\s*([A-Z0-9]+(?:-[0-9]+)?)\b", r"\1\2", text)
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped or re.fullmatch(r"Version 1\.2 \d+ / 72", stripped):
                continue
            heading = re.match(r"^(13\.\d\.\d+) (.+)$", stripped)
            if heading:
                section = f"{heading.group(1)} {heading.group(2).strip()}"
                current = None
                continue
            if stripped.startswith("Rule Message") or stripped.startswith("Rule ") and "Context" in stripped:
                continue
            match = re.match(r"^(BR-[A-Z0-9]+(?:-[A-Z0-9]+)*)\s*(.*)$", stripped)
            if match and not stripped.startswith("BR-S)"):
                current = {
                    "rule_id": match.group(1),
                    "pdf_page": page_number,
                    "section": section,
                    "raw": match.group(2).strip(),
                }
                rules.append(current)
                continue
            if current is not None:
                current["raw"] += " " + stripped

    seen: set[str] = set()
    output = []
    for item in rules:
        if item["rule_id"] in seen:
            raise SystemExit(f"Duplicate rule extracted: {item['rule_id']}")
        seen.add(item["rule_id"])
        section_no = (item["section"] or "").split(" ")[0]
        raw = " ".join(item["raw"].split())
        output.append(
            {
                "rule_id": item["rule_id"],
                "family": FAMILY_BY_SECTION.get(section_no, "UNKNOWN"),
                "message": clean_message(item["rule_id"], raw),
                "official_text": raw,
                "source_id": source_id,
                "section": item["section"],
                "pdf_page": item["pdf_page"],
            }
        )
    return output


def _cell(value) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).replace(" ", " ").split())
    return text or None


def _limit(value) -> int | None:
    text = _cell(value)
    if not text or text in {"-", "_"}:
        return None
    digits = re.sub(r"[^0-9]", "", text)
    return int(digits) if digits else None


def _rule_list(value) -> list[str]:
    text = _cell(value) or ""
    return re.findall(r"BR-[A-Z0-9]+(?:-[A-Z0-9]+)*", text)


def extract_data_dictionary(xlsx_path: Path, source_id: str) -> list[dict]:
    import warnings

    import openpyxl

    warnings.filterwarnings("ignore", message="Unknown extension is not supported")
    workbook = openpyxl.load_workbook(str(xlsx_path), read_only=True, data_only=True)
    sheet = workbook["Data dictionary"]
    terms = []
    for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        if row_number < 4:
            continue
        name = _cell(row[0])
        term_id = _cell(row[5])
        path = _cell(row[7])
        if not name or not path:
            continue
        status = {doc: (_cell(row[14 + index]) or "").upper() or None for index, doc in enumerate(DOC_TYPES)}
        terms.append(
            {
                "row": row_number,
                "name": name,
                "description": _cell(row[1]),
                "resolution_annex_mapping": _cell(row[2]),
                "category": _cell(row[3]),
                "group_id": (_cell(row[4]) or "").strip(" -") or None,
                "term_id": term_id.replace(" ", " ") if term_id else None,
                "ubl_path": path,
                "cardinality": _cell(row[8]),
                "data_type": _cell(row[9]),
                "en16931_rules": _rule_list(row[11]),
                "ksa_rules": _rule_list(row[12]),
                "ksa_status": status,
                "ksa_format": _cell(row[20]),
                "min_chars_standard": _limit(row[24]),
                "min_chars_simplified": _limit(row[25]),
                "max_chars": _limit(row[26]),
                "example": _cell(row[27]),
                "source_id": source_id,
                "source_locator": f"Sheet 'Data dictionary', row {row_number}",
            }
        )
    return terms


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if committed catalog differs from a rebuild.")
    args = parser.parse_args()

    manifest = verify_manifest()
    documents = {item["source_id"]: item for item in manifest["documents"]}
    rules = extract_rules(OFFICIAL / documents["SRC-XML-1.2"]["file"], "SRC-XML-1.2")
    terms = extract_data_dictionary(OFFICIAL / documents["SRC-DD-2023-05-19"]["file"], "SRC-DD-2023-05-19")

    outputs = {
        "official_rules.json": {
            "catalog_version": manifest["catalog_version"],
            "generated_from": {
                k: {"file": v["file"], "sha256": v["sha256"]}
                for k, v in documents.items()
                if k in {"SRC-XML-1.2", "SRC-DD-2023-05-19"}
            },
            "rule_count": len(rules),
            "rules": rules,
        },
        "data_dictionary.json": {
            "catalog_version": manifest["catalog_version"],
            "generated_from": {
                "SRC-DD-2023-05-19": {
                    "file": documents["SRC-DD-2023-05-19"]["file"],
                    "sha256": documents["SRC-DD-2023-05-19"]["sha256"],
                }
            },
            "document_types": list(DOC_TYPES),
            "status_legend": {"M": "Mandatory", "O": "Optional", "C": "Conditional", "NA": "Not applicable"},
            "term_count": len(terms),
            "terms": terms,
        },
    }
    CATALOG.mkdir(parents=True, exist_ok=True)
    changed = []
    for name, payload in outputs.items():
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        target = CATALOG / name
        if args.check:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                changed.append(name)
        else:
            target.write_text(text, encoding="utf-8")
    if args.check and changed:
        print("Catalog out of date: " + ", ".join(changed), file=sys.stderr)
        return 1
    print(f"rules={len(rules)} terms={len(terms)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
