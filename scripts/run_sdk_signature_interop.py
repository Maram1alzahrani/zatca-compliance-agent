#!/usr/bin/env python3
"""Two-way signature interoperability check with the official ZATCA SDK.

1. SDK -> engine: the SDK signs our samples with its test certificate; this
   engine must verify every stamp check (SFIS-STAMP-*).
2. engine -> SDK: this project's signer signs samples with the SDK's test key
   and certificate (read from the local SDK folder, never copied), and the
   SDK's -validate must report XSD, EN, KSA, QR, SIGNATURE and PIH results.

SDK 3.0.8 expects the 2021 QR layout (tag 7 = public key, 8/9 = signature r/s
as Java BigInteger bytes), so step 2 writes that layout; the engine's own
samples use the 2023 layout (7 = signature, 8 = public key, 9 = certificate
signature).

Usage: ZATCA_SDK_HOME=~/Desktop/zatca-envoice-sdk-203 python3 scripts/run_sdk_signature_interop.py
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature  # noqa: E402
from lxml import etree  # noqa: E402

from src.datasets.builder import _build_unsigned, build_invoice, to_bytes  # noqa: E402
from src.datasets.scenarios import SCENARIOS  # noqa: E402
from src.parsers import NS  # noqa: E402
from src.security.qr import encode_tlv  # noqa: E402
from src.security.xades import public_key_der, sign_invoice  # noqa: E402
from src.validators import CheckStatus, validate_invoice  # noqa: E402

SCRIPT = PROJECT_ROOT / "scripts" / "zatca_sdk_validate.sh"
SIMPLIFIED = ("simplified_invoice", "simplified_credit_note", "simplified_debit_note", "simplified_summary", "simplified_private_education")
STAGES = ("XSD", "EN", "KSA", "QR", "SIGNATURE", "PIH")


def java_bytes(value: int) -> bytes:
    return value.to_bytes(value.bit_length() // 8 + 1, "big")


def sdk_identity(sdk: Path):
    folder = sdk / "Data" / "Certificates"
    key_text = (folder / "ec-secp256k1-priv-key.pem").read_text().strip()
    if "BEGIN" not in key_text:
        key_text = f"-----BEGIN EC PRIVATE KEY-----\n{key_text}\n-----END EC PRIVATE KEY-----\n"
    key = serialization.load_pem_private_key(key_text.encode(), password=None)
    cert_body = "".join(line for line in (folder / "cert.pem").read_text().split() if "-----" not in line and "CERTIFICATE" not in line)
    return key, x509.load_der_x509_certificate(base64.b64decode(cert_body))


def sdk_run(sdk: Path, *args: str) -> str:
    env = {**os.environ, "ZATCA_SDK_HOME": str(sdk)}
    completed = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env, timeout=180)
    return completed.stdout + completed.stderr


def sdk_validate(sdk: Path, path: Path) -> dict:
    output = sdk_run(sdk, str(path))
    stages = {stage: m.group(1) for stage in STAGES if (m := re.search(rf"\[{stage}\] validation result : (\w+)", output))}
    verdict = re.search(r"GLOBAL VALIDATION RESULT\s*[-=:]\s*(\w+)", output)
    codes = re.findall(r"CODE : ([\w-]+)", output)
    return {"stages": stages, "global": verdict.group(1) if verdict else "NO_RESULT", "codes": codes}


def sdk_sign(sdk: Path, source: Path, target: Path) -> bool:
    config_dir = Path(tempfile.mkdtemp())
    jar = next((sdk / "Apps").glob("cli-*-jar-with-dependencies.jar"))
    version = jar.name.split("-")[1]
    schematrons = sdk / "Data" / "Rules" / "schematrons"
    config = {
        "xsdPath": str(sdk / "Data/Schemas/xsds/UBL2.1/xsd/maindoc/UBL-Invoice-2.1.xsd"),
        "enSchematron": str(schematrons / "CEN-EN16931-UBL.xsl"),
        "zatcaSchematron": str(next(schematrons.glob("*ZATCA*.xsl"))),
        "certPath": str(sdk / "Data/Certificates/cert.pem"),
        "privateKeyPath": str(sdk / "Data/Certificates/ec-secp256k1-priv-key.pem"),
        "pihPath": str(sdk / "Data/PIH/pih.txt"),
        "certPassword": "123456789",
        "inputPath": str(sdk / "Data/Input"),
        "usagePathFile": str(sdk / "Configuration/usage.txt"),
    }
    (config_dir / "config.json").write_text(json.dumps(config))
    env = {**os.environ, "SDK_CONFIG": str(config_dir / "config.json"), "FATOORA_HOME": str(sdk / "Apps")}
    subprocess.run(
        ["java", "-Djdk.module.illegalAccess=deny", "-Djdk.sunec.disableNative=false", "-jar", str(jar), "--globalVersion", version,
         "-certpassword", "123456789", "-sign", "-invoice", str(source), "-signedInvoice", str(target)],
        capture_output=True, text=True, env=env, cwd=config_dir, timeout=180,
    )
    return target.exists()


def main() -> int:
    sdk = Path(os.environ.get("ZATCA_SDK_HOME", "")).expanduser()
    if not (sdk / "Apps").exists():
        raise SystemExit("Set ZATCA_SDK_HOME to the extracted SDK folder.")
    out = PROJECT_ROOT / "external_fixtures" / "zatca_sdk" / "interop"
    out.mkdir(parents=True, exist_ok=True)
    key, cert = sdk_identity(sdk)
    results = {"sdk_signed_verified_by_engine": [], "engine_signed_validated_by_sdk": []}

    for name in SIMPLIFIED + ("standard_invoice",):
        source = out / f"{name}.unsigned.xml"
        source.write_bytes(to_bytes(build_invoice(SCENARIOS[name](0))))
        target = out / f"{name}.sdk-signed.xml"
        if target.exists():
            target.unlink()
        if not sdk_sign(sdk, source, target):
            results["sdk_signed_verified_by_engine"].append({"scenario": name, "error": "SDK did not sign"})
            continue
        report = validate_invoice(target, validation_date=date(2026, 11, 29))
        stamp = {c.rule_id: c.status.value for c in report.checks if c.rule_id.startswith("SFIS-STAMP")}
        results["sdk_signed_verified_by_engine"].append(
            {"scenario": name, "stamp_checks": stamp, "all_stamp_checks_pass": all(v == "PASS" for v in stamp.values())}
        )
        source.unlink()

    for name in SIMPLIFIED:
        spec = SCENARIOS[name](0)
        root = etree.fromstring(to_bytes(_build_unsigned(spec)))
        timestamp = f"{spec.issue_date}T{spec.issue_time.rstrip('Z')}Z"
        digest, signature = sign_invoice(root, key, cert, timestamp)
        r, s = decode_dss_signature(signature)
        qr = root.xpath("cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject", namespaces=NS)[0]
        qr.text = encode_tlv(
            {
                1: spec.seller.name,
                2: spec.seller.vat or "",
                3: timestamp,
                4: root.xpath("string(cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount)", namespaces=NS),
                5: root.xpath("string(cac:TaxTotal[cac:TaxSubtotal]/cbc:TaxAmount)", namespaces=NS),
                6: digest,
                7: public_key_der(cert),
                8: java_bytes(r),
                9: java_bytes(s),
            }
        )
        path = out / f"{name}.engine-signed-legacy-qr.xml"
        path.write_bytes(etree.tostring(root.getroottree(), xml_declaration=True, encoding="UTF-8"))
        results["engine_signed_validated_by_sdk"].append({"scenario": name, **sdk_validate(sdk, path)})

    engine_ok = sum(item.get("all_stamp_checks_pass", False) for item in results["sdk_signed_verified_by_engine"])
    reached = [i for i in results["engine_signed_validated_by_sdk"] if "SIGNATURE" in i["stages"]]
    sig_ok = sum(i["stages"]["SIGNATURE"] == "PASSED" for i in reached)
    stopped = [i["scenario"] for i in results["engine_signed_validated_by_sdk"] if "SIGNATURE" not in i["stages"]]
    results["summary"] = {
        "sdk_signed_documents_verified_by_engine": f"{engine_ok}/{len(results['sdk_signed_verified_by_engine'])}",
        "engine_signed_signature_accepted_where_sdk_reached_signature_stage": f"{sig_ok}/{len(reached)}",
        "sdk_stopped_before_signature_stage": stopped,
        "engine_signed_documents_fully_passed_by_sdk": f"{sum(i['global'] == 'PASSED' for i in results['engine_signed_validated_by_sdk'])}/{len(results['engine_signed_validated_by_sdk'])}",
    }
    target = PROJECT_ROOT / "evaluation" / "results" / "sdk_signature_interop.json"
    target.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results["summary"], indent=2))
    for item in results["engine_signed_validated_by_sdk"]:
        print(item["scenario"], item["stages"], item["global"], item["codes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
