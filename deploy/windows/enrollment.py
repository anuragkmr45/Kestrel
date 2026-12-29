"""Prepare a local TLS server key and signed CSR. No trust changes, bearer, issuer, socket or service."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from . import fixture, gateway, identity_store as store, pilot_gates
from .offline_checks import require

KEY, REQUEST = "server.key", "issuer-request.csr"
RETIRED = "server.csr"  # First offline draft. Keep local only. Never submit it to the issuer.
SUBJECT = b"Kestrel synthetic server"


def config(address):
    require(gateway.private_address(address), "private_address")
    # MAC-R08-003. The issuer assigns all extensions from its own approved configuration.
    return b"[req]\nprompt=no\ndistinguished_name=dn\n[dn]\nCN=" + SUBJECT + b"\n"


def verify_profile(output):
    text = output.decode("ascii")
    require(text.count("Attributes:") == text.count("Signature Algorithm:") == 1
            and "ASN1 OID: prime256v1" in text and "Signature Algorithm: ecdsa-with-SHA256" in text,
            "request_profile")
    block = text.split("Attributes:")[1].split("Signature Algorithm:")[0]
    require(" ".join(block.split()) in ("(none)", "(none) Requested Extensions:"), "requested_extensions")


def prepare(folder, owner, address, openssl, *, create):
    """Caller supplies the protected store and a unique preferred private host address."""
    settings = config(address)
    require(folder.resolve(strict=True) == folder and not folder.is_relative_to(fixture.ROOT), "service_directory")
    store.check_path(folder, owner, directory=True)
    names = {f.name for f in folder.iterdir()}
    require(names in (set(), {KEY, REQUEST}, {KEY, RETIRED}, {KEY, RETIRED, REQUEST}), "review_existing_store")
    require(REQUEST in names or create, "no_request")

    def run(*args, source=b"", output=subprocess.PIPE):
        return subprocess.run([str(openssl), *args], cwd=folder, input=source, stdout=output,
                              stderr=subprocess.PIPE, check=True, timeout=8).stdout

    def emit(name, *args, source=b""):
        # Inspect the inherited ACL on an exclusively created, still empty file before writing.
        path = folder / name
        with path.open("xb") as out:
            store.check_sddl(store.query(store.ACL, path), owner, directory=False)
            info = path.lstat()
            require(os.path.samestat(info, os.fstat(out.fileno())) and info.st_nlink == 1
                    and path.resolve(strict=True) == path, "unexpected_output")
            run(*args, source=source, output=out)
            out.flush()
            os.fsync(out.fileno())
        store.check_path(path, owner, directory=False)

    for name in sorted(names):
        store.check_path(folder / name, owner, directory=False)
    if not names:
        emit(KEY, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")
    public = run("pkey", "-in", KEY, "-pubout")
    if RETIRED in names and REQUEST not in names:
        run("req", "-in", RETIRED, "-verify", "-noout")
        require(public and public == run("req", "-in", RETIRED, "-noout", "-pubkey")
                and run("req", "-in", RETIRED, "-noout", "-subject", "-nameopt", "RFC2253").strip()
                == b"subject=CN=Kestrel synthetic pairing", "review_retired_request")
    if REQUEST not in names:
        emit(REQUEST, "req", "-new", "-key", KEY, "-sha256", "-config", "-", source=settings)
    verify_profile(run("req", "-in", REQUEST, "-noout", "-verify", "-text"))
    subject = run("req", "-in", REQUEST, "-noout", "-subject", "-nameopt", "RFC2253").strip()
    require(subject == b"subject=CN=" + SUBJECT, "request_subject")
    require(public and public == run("req", "-in", REQUEST, "-noout", "-pubkey"), "request_key")
    require({p.name for p in folder.iterdir()} == names | {KEY, REQUEST}, "review_existing_store")
    return dict(created=REQUEST not in names, key_created=not names, request_verified=True,
                requested_extensions=0, credential_issued=False, listener_started=False, certificate_installed=False)


def request(*, create=False):
    # Only offline preparation. The R08 gate still guards every pairing listener.
    pilot_gates.check("K19")
    folder, owner = store.directory()
    choices = store.candidates()
    require(len(choices) == 1, "review_private_interface")
    openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
    require(openssl.is_file() and openssl.resolve() == openssl
            and not any(os.environ.get(k) for k in ("OPENSSL_CONF", "OPENSSL_MODULES", "OPENSSL_ENGINES")),
            "openssl_required")
    result = prepare(folder, owner, choices[0], openssl, create=create)
    store.network(choices[0])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true", help="Prepare the MAC-R08-003 request without replacing files")
    action.add_argument("--check", action="store_true", help="Read and verify the pending key and CSR")
    try:
        print(json.dumps(request(create=parser.parse_args().prepare), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit("Enrollment held. Preserve the private files and check store, address and request.")
