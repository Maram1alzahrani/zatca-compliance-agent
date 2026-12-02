#!/usr/bin/env bash
# Run the official ZATCA SDK validator on one invoice without modifying the SDK folder.
# Usage: ZATCA_SDK_HOME=~/Desktop/zatca-envoice-sdk-203 scripts/zatca_sdk_validate.sh invoice.xml
set -euo pipefail
SDK="${ZATCA_SDK_HOME:?set ZATCA_SDK_HOME to the extracted SDK folder}"
INVOICE="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
JAR="$(ls "$SDK"/Apps/cli-*-jar-with-dependencies.jar | head -1)"
VERSION="$(basename "$JAR" | sed -E 's/cli-(.*)-jar-with-dependencies.jar/\1/')"
ENS="$(ls "$SDK"/Data/Rules/schematrons/CEN-EN16931-UBL.xsl)"
KSA="$(ls "$SDK"/Data/Rules/schematrons/*ZATCA*.xsl | head -1)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cat > "$WORK/config.json" <<JSON
{"xsdPath":"$SDK/Data/Schemas/xsds/UBL2.1/xsd/maindoc/UBL-Invoice-2.1.xsd","enSchematron":"$ENS","zatcaSchematron":"$KSA","certPath":"$SDK/Data/Certificates/cert.pem","privateKeyPath":"$SDK/Data/Certificates/ec-secp256k1-priv-key.pem","pihPath":"$SDK/Data/PIH/pih.txt","certPassword":"123456789","inputPath":"$SDK/Data/Input","usagePathFile":"$SDK/Configuration/usage.txt"}
JSON
cd "$WORK"
SDK_CONFIG="$WORK/config.json" FATOORA_HOME="$SDK/Apps" java -Djdk.module.illegalAccess=deny -Djdk.sunec.disableNative=false \
  -jar "$JAR" --globalVersion "$VERSION" -certpassword 123456789 -validate -invoice "$INVOICE"
