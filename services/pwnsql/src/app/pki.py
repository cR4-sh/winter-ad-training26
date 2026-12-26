import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID as EKU, NameOID

PKI = Path("/pki")
HOST = "psql.k67s.cloud"
PEM = serialization.Encoding.PEM
CA = x509.load_pem_x509_certificate((PKI / "ca.crt").read_bytes())
KEY = serialization.load_pem_private_key((PKI / "ca.key").read_bytes(), None)
CA_PEM = (PKI / "ca.crt").read_bytes()

def common_name(db_user):
    return f"{db_user}.{HOST}"

def check_hostname(name):
    if not re.fullmatch(r"[a-z0-9._-]{1,253}", name) or any(
        not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in name.split(".")
    ):
        raise ValueError("Enter a valid lowercase hostname.")
    if name == "k67s.cloud" or name.endswith(".k67s.cloud"):
        raise ValueError("This hostname is reserved by PG Commons.")

def sign(cn, public_key, usages):
    now = datetime.now(timezone.utc)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    return (x509.CertificateBuilder().subject_name(subject).issuer_name(CA.subject)
            .public_key(public_key).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(cn)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage(usages), critical=False)
            .sign(KEY, hashes.SHA256()))

def issue(db_user, hostname=None):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cert = sign(hostname or common_name(db_user), key.public_key(), [EKU.CLIENT_AUTH])
    return cert, key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()

def revoke(serials):
    now = datetime.now(timezone.utc)
    crl = (x509.CertificateRevocationListBuilder().issuer_name(CA.subject)
           .last_update(now).next_update(now + timedelta(days=3650)))
    for serial in serials:
        crl = crl.add_revoked_certificate(
            x509.RevokedCertificateBuilder().serial_number(serial).revocation_date(now).build())
    tmp = PKI / "ca.crl.new"
    tmp.write_bytes(crl.sign(KEY, hashes.SHA256()).public_bytes(PEM))
    tmp.replace(PKI / "ca.crl")
