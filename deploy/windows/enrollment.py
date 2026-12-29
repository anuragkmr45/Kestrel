"""Prepare a local TLS server key and signed CSR. No trust changes, bearer, issuer, socket or service."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from . import fixture, gateway, identity_store as store, pilot_gates, private_endpoint
from .offline_checks import require

KEY, REQUEST = "server.key", "server.csr"


def config(address):
    require(gateway.private_address(address), "private_address")
    return (b"[req]\nprompt=no\ndistinguished_name=dn\nreq_extensions=ext\n"
            b"[dn]\nCN=Kestrel synthetic pairing\n[ext]\nbasicConstraints=critical,CA:FALSE\n"
            b"keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
            b"subjectAltName=IP:" + address.encode("ascii") + b"\n")


def verify_extensions(output, address):
    text = output.decode("ascii")
    require(text.count("Requested Extensions:") == 1 and text.count("Signature Algorithm:") == 1,
            "request_profile")
    block = text.split("Requested Extensions:")[1].split("Signature Algorithm:")[0]
    lines = [line.strip() for line in block.strip().splitlines()]
    require(lines[2:4] == ["X509v3 Key Usage: critical", "Digital Signature"], "request_usage")
    private_endpoint.server_extensions("\n".join(lines[:2] + lines[4:]).encode("ascii"), address)


def prepare(folder, owner, address, openssl, *, create):
    """Caller supplies the protected store and a unique preferred private host address."""
    settings = config(address)
    require(folder.resolve(strict=True) == folder and not folder.is_relative_to(fixture.ROOT), "service_directory")
    store.check_path(folder, owner, directory=True)
    names = {f.name for f in folder.iterdir()}
    require(names in (set(), {KEY, REQUEST}), "review_existing_store")
    require(names or create, "no_request")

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

    if not names:
        emit(KEY, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")
        emit(REQUEST, "req", "-new", "-key", KEY, "-sha256", "-config", "-", source=settings)
    else:
        for name in (KEY, REQUEST):
            store.check_path(folder / name, owner, directory=False)
    verify_extensions(run("req", "-in", REQUEST, "-noout", "-verify", "-text"), address)
    public = run("pkey", "-in", KEY, "-pubout")
    require(public and public == run("req", "-in", REQUEST, "-noout", "-pubkey"), "request_key")
    require({p.name for p in folder.iterdir()} == {KEY, REQUEST}, "review_existing_store")
    return dict(created=not names, request_verified=True, credential_issued=False,
                listener_started=False, certificate_installed=False)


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
    action.add_argument("--prepare", action="store_true", help="Create once in the empty R08 store")
    action.add_argument("--check", action="store_true", help="Read and verify the pending key and CSR")
    try:
        print(json.dumps(request(create=parser.parse_args().prepare), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit("Enrollment held. Preserve the private files and check store, address and request.")
