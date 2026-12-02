#!/usr/bin/env python3
"""Extract rule IDs, severities, messages and code lists from the official ZATCA SDK Schematron.

The SDK is not redistributed. This script reads the compiled Schematron XSL
files from a local SDK folder and writes kb/catalog/sdk_rules.json with:
  * every failed-assert: rule id, flag (error/warning), message, XPath test
  * the SDK and file checksums the values came from

Usage: python3 scripts/extract_sdk_rules.py ~/Desktop/zatca-envoice-sdk-203
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "kb" / "catalog" / "sdk_rules.json"
SVRL = "http://purl.oclc.org/dsdl/svrl"
XSL = "http://www.w3.org/1999/XSL/Transform"


def extract(path: Path, source: str) -> list[dict]:
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, huge_tree=True)
    root = etree.parse(str(path), parser).getroot()
    rules = []
    for node in root.iter(f"{{{SVRL}}}failed-assert"):
        rule_id = node.get("id")
        text_node = node.find(f"{{{SVRL}}}text")
        message = " ".join("".join(text_node.itertext()).split()) if text_node is not None else ""
        message = re.sub(r"^\[[^\]]+\]-?\s*", "", message)
        test = node.find(f"{{{XSL}}}attribute[@name='test']")
        parent_if = node.getparent()
        condition = parent_if.get("test") if parent_if is not None and parent_if.tag == f"{{{XSL}}}if" else None
        rules.append(
            {
                "rule_id": rule_id,
                "flag": node.get("flag"),
                "message": message,
                "assert": " ".join((test.text or "").split()) if test is not None else None,
                "fires_when": " ".join(condition.split()) if condition else None,
                "schematron": source,
            }
        )
    return rules


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk_dir", type=Path)
    args = parser.parse_args()
    schematrons = args.sdk_dir / "Data" / "Rules" / "schematrons"
    files = sorted(schematrons.glob("*.xsl"))
    if not files:
        raise SystemExit(f"No Schematron XSL files under {schematrons}")
    jars = sorted(p.name for p in args.sdk_dir.rglob("*.jar"))
    all_rules: dict[str, list[dict]] = {}
    for path in files:
        for item in extract(path, path.name):
            all_rules.setdefault(item["rule_id"], []).append(item)
    payload = {
        "sdk_folder": args.sdk_dir.name,
        "sdk_jars": jars,
        "schematrons": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "note": "Values are read from the official ZATCA SDK Schematron. The SDK itself is not redistributed.",
        "assertion_count": sum(len(v) for v in all_rules.values()),
        "rules": all_rules,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(all_rules)} rule ids, {payload['assertion_count']} assertions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
