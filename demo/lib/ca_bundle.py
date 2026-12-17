"""Write certifi's roots plus the roots Windows trusts for web servers to one PEM file.

Antivirus HTTPS scanning re-signs traffic with a root only Windows knows about.
Certificate checks stay on; Python just trusts what Windows already trusts.
"""
import ssl
import sys

import certifi

SERVER_AUTH = "1.3.6.1.5.5.7.3.1"
pem = open(certifi.where(), encoding="utf-8").read()
if hasattr(ssl, "enum_certificates"):
    for der, kind, trust in ssl.enum_certificates("ROOT"):
        if kind == "x509_asn" and (trust is True or SERVER_AUTH in trust):
            pem += "\n" + ssl.DER_cert_to_PEM_cert(der)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    f.write(pem)
