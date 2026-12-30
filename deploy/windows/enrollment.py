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
RETIRED = "issuer-request.csr"  # Unsubmitted MAC-R08-003 alternative. Never select it.
SUBJECT = b"Kestrel synthetic pairing"


MODEL_KEY = store.MODEL_FILES[-1]
MODEL_REQUEST = "model-server.csr"
MODEL_SUBJECT = b"Kestrel synthetic model"


def config(address, *, model=False):
    require(type(model) is bool and gateway.private_address(address), "private_address")
    subject = MODEL_SUBJECT if model else SUBJECT
    # MAC-R08-004. The issuer compares scope and applies its own independent constraints.
    return (b"[req]\nprompt=no\ndistinguished_name=dn\nreq_extensions=ext\n[dn]\nCN=" + subject
            + b"\n[ext]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
            b"extendedKeyUsage=serverAuth\nsubjectAltName=IP:" + address.encode("ascii") + b"\n")


def verify_profile(output, address):
    text = output.decode("ascii")
    require(text.count("Attributes:") == text.count("Signature Algorithm:") == 1
            and "ASN1 OID: prime256v1" in text and "Signature Algorithm: ecdsa-with-SHA256" in text,
            "request_profile")
    block = text.split("Attributes:")[1].split("Signature Algorithm:")[0]
    lines = [line.strip() for line in block.strip().splitlines()]
    require(lines[:2] == ["Requested Extensions:", "X509v3 Basic Constraints: critical"]
            and lines[3:5] == ["X509v3 Key Usage: critical", "Digital Signature"], "request_usage")
    private_endpoint.server_extensions("\n".join(lines[1:]).encode("ascii"), address)


def retired_pair(folder, names, owner):
    """A separate model enrollment must preserve an inactive R08 identity and all its evidence."""
    config_name, _, root, leaf, key = store.FILES
    retained = {config_name, root, leaf, key, REQUEST}
    if RETIRED in names:
        retained.add(RETIRED)
    require(names in (retained, retained | {MODEL_KEY, MODEL_REQUEST}), "review_retired_store")
    store.check_path(folder / config_name, owner, directory=False)
    _, raw = private_endpoint._read(folder / config_name)
    previous = fixture.decode(raw, 2048)
    require(type(previous) is dict and set(previous) == private_endpoint.CONFIG
            and previous["enabled"] is False and previous["protocol"] == "MAC-R08-001",
            "unretired_pair")
    return names - retained


def prepare(folder, owner, address, openssl, *, create, expected_request=None, model=False):
    """Caller supplies the protected store and a unique preferred private host address."""
    settings = config(address, model=model)
    key, request_name = (MODEL_KEY, MODEL_REQUEST) if model else (KEY, REQUEST)
    subject_name = MODEL_SUBJECT if model else SUBJECT
    require(expected_request is None or (not create and type(expected_request) is bytes
                                         and 0 < len(expected_request) <= 4096), "request_candidate")
    require(folder.resolve(strict=True) == folder and not folder.is_relative_to(fixture.ROOT), "service_directory")
    store.check_path(folder, owner, directory=True)
    names = {f.name for f in folder.iterdir()}
    if model:
        active = retired_pair(folder, names, owner)
    else:
        require(names in (set(), {KEY, REQUEST}, {KEY, RETIRED, REQUEST}), "review_existing_store")
        active = names
    require(request_name in active or create, "no_request")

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
    if not active:
        emit(key, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")
    public = run("pkey", "-in", key, "-pubout")
    if model:
        require(public != run("pkey", "-in", KEY, "-pubout"), "separate_model_key")
    if request_name not in active:
        emit(request_name, "req", "-new", "-key", key, "-sha256", "-config", "-", source=settings)
    # The parser can accept the first PEM object and ignore extra bytes. Check the
    # exact send buffer, not just the first parsed request or a succession of files.
    source = folder / request_name
    stamp, raw = private_endpoint._read(source)
    require(0 < len(raw) <= 4096 and (expected_request is None or expected_request == raw),
            "request_changed")
    require(run("req", "-inform", "PEM", "-outform", "PEM", source=raw) == raw, "request_encoding")
    verified = subprocess.run([str(openssl), "req", "-noout", "-verify"], cwd=folder, input=raw,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=8)
    require(verified.returncode == 0 and verified.stdout.strip() == b"Certificate request self-signature verify OK",
            "request_signature")
    verify_profile(run("req", "-noout", "-text", source=raw), address)
    subject = run("req", "-noout", "-subject", "-nameopt", "RFC2253", source=raw).strip()
    require(subject == b"subject=CN=" + subject_name, "request_subject")
    require(public and public == run("req", "-noout", "-pubkey", source=raw), "request_key")
    require(private_endpoint._read(source)[0] == stamp, "request_changed")
    require({p.name for p in folder.iterdir()} == names | {key, request_name}, "review_existing_store")
    return dict(created=request_name not in active, key_created=not active, request_verified=True,
                requested_extensions=4, credential_issued=False, listener_started=False, certificate_installed=False)


def request(*, create=False, expected_request=None, model=False):
    # Offline only. A model enrollment also requires joint R08 and R05 evidence.
    pilot_gates.check("K21" if model else "K19")
    folder, owner = store.directory()
    choices = store.candidates()
    require(len(choices) == 1, "review_private_interface")
    openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
    require(openssl.is_file() and openssl.resolve() == openssl
            and not any(os.environ.get(k) for k in ("OPENSSL_CONF", "OPENSSL_MODULES", "OPENSSL_ENGINES")),
            "openssl_required")
    result = prepare(folder, owner, choices[0], openssl, create=create, expected_request=expected_request, model=model)
    store.network(choices[0])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true", help="Prepare the MAC-R08-004 request without replacing files")
    action.add_argument("--check", action="store_true", help="Read and verify the pending key and CSR")
    parser.add_argument("--model", action="store_true", help="Use only the separate, gated MAC-K21-007 identity")
    try:
        args = parser.parse_args()
        print(json.dumps(request(create=args.prepare, model=args.model), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit("Enrollment held. Preserve the private files and check store, address and request.")
