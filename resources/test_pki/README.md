# Test signing identity (NOT a ZATCA certificate)

A self-signed secp256k1 key and certificate, generated locally by
`src/security/xades.generate_test_identity()`. It is used only to give the
synthetic simplified invoices a real XAdES stamp, so that the
signature and QR checks can be exercised.

* It is not issued by ZATCA's CA and will be rejected by the FATOORA platform.
* The private key is deliberately unencrypted and public. Never use it for real invoices.
