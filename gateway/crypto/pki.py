"""Experiment CA and role-bound X.509 certificate issuance."""

import argparse
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from gateway.audit.events import event
from gateway.identity.registry import Registry, subject_dns


def private_dir(path):
    path.mkdir(mode=0o700)
    return path


def write_new(path, data, mode=0o644):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def write_key(path, key):
    write_new(path, key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ), 0o600)


def common_name(value):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, value)])


def builder(subject, issuer, key, before, after):
    return (
        x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(before).not_valid_after(after)
    )


def create_ca(directory):
    private_dir(directory)
    key = ec.generate_private_key(ec.SECP256R1())
    name = common_name("Embodied Firewall Experiment CA")
    now = datetime.now(timezone.utc)
    cert = (builder(name, name, key, now - timedelta(minutes=5), now + timedelta(days=366))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, None, None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    write_key(directory / "ca.key", key)
    write_new(directory / "ca.pem", cert.public_bytes(serialization.Encoding.PEM))
    return cert


def issue(ca, directory, role, device_id, *, before=None, after=None):
    dns = subject_dns(role, device_id)
    now = datetime.now(timezone.utc)
    issuer = x509.load_pem_x509_certificate((ca / "ca.pem").read_bytes())
    key_file = ca / "ca.key"
    if key_file.stat().st_mode & 0o077:
        raise ValueError("CA private key must have mode 0600")
    signer = serialization.load_pem_private_key(key_file.read_bytes(), password=None)
    key = ec.generate_private_key(ec.SECP256R1())
    after = after or min(now + timedelta(days=30), issuer.not_valid_after_utc)
    purposes = []
    if role in ("robot", "gateway"):
        purposes.append(ExtendedKeyUsageOID.CLIENT_AUTH)
    if role in ("gateway", "cloud"):
        purposes.append(ExtendedKeyUsageOID.SERVER_AUTH)
    cert = (builder(common_name(f"EFW {role} {device_id[:40]}"), issuer.subject, key, before or now - timedelta(minutes=3), after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, None, None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage(purposes), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()), critical=False)
            .sign(signer, hashes.SHA256()))
    private_dir(directory)
    write_key(directory / "key.pem", key)
    write_new(directory / "cert.pem", cert.public_bytes(serialization.Encoding.PEM))
    write_new(directory / "ca.pem", issuer.public_bytes(serialization.Encoding.PEM))
    return cert.fingerprint(hashes.SHA256()).hex()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    ca = actions.add_parser("ca")
    ca.add_argument("directory", type=Path)
    sign = actions.add_parser("issue")
    sign.add_argument("ca", type=Path)
    sign.add_argument("directory", type=Path)
    registry = actions.add_parser("registry")
    for action in (sign, registry):
        action.add_argument("role", choices=("cloud", "gateway", "robot"))
        action.add_argument("id")
    registry.add_argument("database", type=Path)
    registry.add_argument("operation", choices=("register", "enable", "disable"))
    registry.add_argument("--cert", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    if args.action == "ca":
        create_ca(args.directory)
        event("experiment_ca_created")
    elif args.action == "issue":
        fingerprint = issue(args.ca, args.directory, args.role, args.id)
        event("certificate_issued", role=args.role, device_id=args.id)
        print(fingerprint)
    else:
        db = Registry(args.database)
        db.initialize()
        if args.operation == "register":
            if args.cert is None:
                parser.error("--cert is required to register an identity")
            certificate = x509.load_pem_x509_certificate(args.cert.read_bytes())
            dns = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            if subject_dns(args.role, args.id) not in dns.get_values_for_type(x509.DNSName):
                parser.error("certificate name does not match the requested identity")
            db.bind(args.role, args.id, certificate.fingerprint(hashes.SHA256()).hex())
        else:
            db.enable(args.role, args.id, args.operation == "enable")
        event("identity_changed", operation=args.operation, role=args.role, device_id=args.id)


if __name__ == "__main__":
    main()
