"""Makes the HTTPS certificate for this PC.

No public company will sign a certificate for a home address like 192.168.1.50, so
this PC does it itself:

1. Make a small certificate authority (CA). The phone is told to trust it once.
2. Use the CA to sign a certificate for this PC.
3. Throw the CA's private key away. It is never written to disk, so nobody can steal
   it later and use it to fake other websites to your phone.

The certificate covers this PC's name and every address on its home network, so it
keeps working when the router gives the PC a different address.
"""
import datetime
import ipaddress
import os
import plistlib
import re
import secrets
import socket
import subprocess
import sys
import uuid

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from paths import CA_CERT, CERTS, DATA, SERVER_CERT, SERVER_KEY, TOKEN_FILE

DAYS = 800          # iPhones refuse certificates that last longer than 825 days
RENEW_DAYS = 30     # make a new one when less than this is left


def local_ip():
    """This PC's address on the home network. A VPN is skipped, because the phone can't reach it."""
    if sys.platform == "win32":
        ask = ("Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.HardwareInterface "
               "-and $_.NetAdapter.Status -eq 'Up' } | ForEach-Object { $_.IPv4Address[0].IPAddress }")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True,
                                 text=True, timeout=15, creationflags=0x08000000).stdout.split()
            if out:
                return str(ipaddress.ip_address(out[0]))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no traffic is sent, it just picks the right network
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def pc_name():
    """This PC's name on the home network, like desktop-abc.local, or None if it can't be used."""
    name = socket.gethostname().lower()
    return name + ".local" if re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", name) else None


def _sign(subject, issuer, public_key, signing_key, extensions):
    now = datetime.datetime.now(datetime.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
               .public_key(public_key).serial_number(x509.random_serial_number())
               .not_valid_before(now - datetime.timedelta(days=1))
               .not_valid_after(now + datetime.timedelta(days=DAYS)))
    for ext, critical in extensions:
        builder = builder.add_extension(ext, critical=critical)
    return builder.sign(signing_key, hashes.SHA256())


def _usage(**on):
    names = ("digital_signature", "content_commitment", "key_encipherment", "data_encipherment",
             "key_agreement", "key_cert_sign", "crl_sign", "encipher_only", "decipher_only")
    return x509.KeyUsage(**{n: on.get(n, False) for n in names})


def _only_me(path):
    """Let only the current Windows user read a file."""
    if sys.platform == "win32":
        user = f"{os.environ.get('USERDOMAIN', '.')}\\{os.environ['USERNAME']}"
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                       check=True, capture_output=True, creationflags=0x08000000)
    else:
        path.chmod(0o600)


def write_whole(path, data):
    """Replace a file in one step, so nobody ever reads half of it."""
    new = path.with_name(path.name + ".new")
    new.write_bytes(data)
    os.replace(new, path)


def make(ip):
    """Make a new CA and server certificate. Phones have to be set up again afterwards."""
    CERTS.mkdir(exist_ok=True)
    label = f"PC Remote ({socket.gethostname()})"
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, label[:64])])
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_id = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    ca = _sign(ca_name, ca_name, ca_key.public_key(), ca_key, [
        (x509.BasicConstraints(ca=True, path_length=0), True),
        (_usage(key_cert_sign=True, crl_sign=True), True),
        (ca_id, False),
    ])

    names = [x509.DNSName("localhost")]
    if pc_name():
        names.append(x509.DNSName(pc_name()))
    names.append(x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
    if ip != "127.0.0.1":
        network = ipaddress.ip_network(f"{ip}/24", strict=False)
        names += [x509.IPAddress(a) for a in network.hosts()]

    key = ec.generate_private_key(ec.SECP256R1())
    cert = _sign(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PC Remote server")]),
                 ca_name, key.public_key(), ca_key, [
        (x509.BasicConstraints(ca=False, path_length=None), True),
        (_usage(digital_signature=True), True),
        (x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False),
        (x509.SubjectAlternativeName(names), False),
        (x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False),
        (x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_id), False),
    ])
    # ca_key goes away when this function ends. It is never saved.

    # Write new files first and swap them in at the end, so a crash can't leave half a certificate.
    new_key = SERVER_KEY.with_suffix(".new")
    new_key.unlink(missing_ok=True)
    new_key.touch()
    _only_me(new_key)  # lock the file down before the key goes in
    new_key.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    os.replace(new_key, SERVER_KEY)
    write_whole(CA_CERT, ca.public_bytes(serialization.Encoding.PEM))
    write_whole(SERVER_CERT, cert.public_bytes(serialization.Encoding.PEM))  # last: serve.py watches it


def usable(ip=None):
    """True if there is a working certificate that is not about to expire and covers this address."""
    try:
        cert = x509.load_pem_x509_certificate(SERVER_CERT.read_bytes())
        key = serialization.load_pem_private_key(SERVER_KEY.read_bytes(), None)
        if key.public_key() != cert.public_key():
            return False
        cert.verify_directly_issued_by(ca_certificate())
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except (OSError, ValueError, TypeError, InvalidSignature, x509.ExtensionNotFound):
        return False
    left = cert.not_valid_after_utc - datetime.datetime.now(datetime.timezone.utc)
    if left < datetime.timedelta(days=RENEW_DAYS):
        return False
    if pc_name() and pc_name() not in names.get_values_for_type(x509.DNSName):
        return False
    return ip is None or ipaddress.ip_address(ip) in names.get_values_for_type(x509.IPAddress)


def prepare(ip=None, upgrade=False):
    """Make sure there is a key for the window and a certificate. Returns True if a new certificate was made.

    Phones have to trust a new certificate again, so the address is only checked when pair.py
    passes one. Starting the PC on another network never replaces the certificate.
    """
    DATA.mkdir(parents=True, exist_ok=True)
    first_time = not SERVER_CERT.exists()
    phones = DATA / "phones.json"
    if first_time or not TOKEN_FILE.exists() or len(TOKEN_FILE.read_bytes()) < 16 or (upgrade and not phones.exists()):
        # Up to version 1.5 all phones shared this token, so replace it. Now it is only for the window on this PC.
        TOKEN_FILE.write_text(secrets.token_urlsafe(24) + "\n")
    if upgrade and not phones.exists():  # not while an older version is still running
        phones.write_text("[]")
    if usable(ip):
        return False
    make(ip or local_ip())
    return True


def ca_certificate():
    return x509.load_pem_x509_certificate(CA_CERT.read_bytes())


def ca_der():
    return ca_certificate().public_bytes(serialization.Encoding.DER)


def ca_fingerprint():
    digest = ca_certificate().fingerprint(hashes.SHA256()).hex().upper()
    return " ".join(digest[i:i + 4] for i in range(0, len(digest), 4))


def ca_label():
    return ca_certificate().subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value


def iphone_profile():
    """The CA wrapped in a configuration profile, which is what iPhones know how to install."""
    der, label = ca_der(), ca_label()
    ids = [str(uuid.uuid5(uuid.NAMESPACE_OID, ca_fingerprint() + part)).upper() for part in "ab"]
    return plistlib.dumps({
        "PayloadType": "Configuration",
        "PayloadVersion": 1,
        "PayloadIdentifier": "pcremote." + ids[0],
        "PayloadUUID": ids[0],
        "PayloadDisplayName": label,
        "PayloadDescription": "Lets this phone open an encrypted connection to PC Remote on your own PC. "
                              "You can remove it at any time.",
        "PayloadContent": [{
            "PayloadType": "com.apple.security.root",
            "PayloadVersion": 1,
            "PayloadIdentifier": "pcremote.ca." + ids[1],
            "PayloadUUID": ids[1],
            "PayloadDisplayName": label,
            "PayloadContent": der,
        }],
    })


if __name__ == "__main__":
    print("      Made a new certificate." if prepare() else "      Keeping your existing certificate.")
