"""Load and integrity-check the official catalog generated from ZATCA sources."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.validators.result import RuleSource


ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = ROOT / "kb" / "catalog"
OFFICIAL_DIR = ROOT / "kb" / "sources" / "official"


class CatalogError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def manifest() -> dict[str, Any]:
    return json.loads((OFFICIAL_DIR / "MANIFEST.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def documents() -> dict[str, dict[str, Any]]:
    return {item["source_id"]: item for item in manifest()["documents"]}


def verify_source_files() -> dict[str, bool]:
    """Return per-document checksum status for the stored official files."""
    status = {}
    for source_id, item in documents().items():
        path = OFFICIAL_DIR / item["file"]
        status[source_id] = path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
    return status


@lru_cache(maxsize=1)
def official_rules() -> dict[str, dict[str, Any]]:
    payload = json.loads((CATALOG_DIR / "official_rules.json").read_text(encoding="utf-8"))
    expected = documents()["SRC-XML-1.2"]["sha256"]
    if payload["generated_from"]["SRC-XML-1.2"]["sha256"] != expected:
        raise CatalogError("official_rules.json was not generated from the manifest's XML standard.")
    rules = {rule["rule_id"]: rule for rule in payload["rules"]}
    if len(rules) != payload["rule_count"]:
        raise CatalogError("official_rules.json rule count mismatch.")
    return rules


@lru_cache(maxsize=1)
def data_dictionary() -> list[dict[str, Any]]:
    payload = json.loads((CATALOG_DIR / "data_dictionary.json").read_text(encoding="utf-8"))
    expected = documents()["SRC-DD-2023-05-19"]["sha256"]
    if payload["generated_from"]["SRC-DD-2023-05-19"]["sha256"] != expected:
        raise CatalogError("data_dictionary.json was not generated from the manifest's data dictionary.")
    return payload["terms"]


@lru_cache(maxsize=1)
def code_lists() -> dict[str, Any]:
    return json.loads((CATALOG_DIR / "code_lists.json").read_text(encoding="utf-8"))["lists"]


@lru_cache(maxsize=1)
def security_requirements() -> dict[str, dict[str, Any]]:
    payload = json.loads((CATALOG_DIR / "security_requirements.json").read_text(encoding="utf-8"))
    return {item["rule_id"]: item for item in payload["requirements"]}


def all_rules() -> dict[str, dict[str, Any]]:
    """Section-13 rules followed by Security Features Standard requirements."""
    return {**official_rules(), **security_requirements()}


@lru_cache(maxsize=1)
def sdk_rules() -> dict[str, Any]:
    """Rules read from the official SDK Schematron, or {} when the SDK has not been extracted."""
    path = CATALOG_DIR / "sdk_rules.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def sdk_severity(rule_id: str) -> str | None:
    entries = sdk_rules().get("rules", {}).get(rule_id)
    if not entries:
        return None
    flags = {(item.get("flag") or "").lower() for item in entries}
    return "error" if "error" in flags else next(iter(flags), None)


def rule_source(rule_id: str) -> RuleSource | None:
    rule = all_rules().get(rule_id)
    if rule is None:
        return None
    doc = documents()[rule["source_id"]]
    return RuleSource(
        source_id=rule["source_id"],
        title=doc["title"],
        version=doc.get("version"),
        section=rule["section"],
        pdf_page=rule["pdf_page"],
        url=doc["url"],
    )


def xsd_source() -> RuleSource:
    doc = documents()["SRC-XML-1.2"]
    return RuleSource(
        source_id="SRC-XML-1.2",
        title=doc["title"],
        version=doc.get("version"),
        section="4 Validation; 12 UBL schemas and namespaces",
        pdf_page="5-6, 34",
        url=doc["url"],
    )
