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


def retired_keys(folder, owner):
    """Keep old synthetic and aborted model grants closed, with their original stops."""
    require(folder.resolve(strict=True) == folder and not folder.is_relative_to(fixture.ROOT), "service_directory")
    store.check_path(folder, owner, directory=True)
    names = {p.name for p in folder.iterdir()}
    config_name, _, root, leaf, key = store.FILES
    retained = {config_name, root, leaf, key, REQUEST}
    if RETIRED in names:
        retained.add(RETIRED)
    model_config, _, model_root, model_leaf, model_key = store.MODEL_FILES
    aborted = {model_config, model_root, model_leaf, model_key, MODEL_REQUEST, "stop"}
    require(names in (retained, retained | aborted), "review_retired_store")

    def disabled(name, protocol):
        store.check_path(folder / name, owner, directory=False)
        _, raw = private_endpoint._read(folder / name)
        previous = fixture.decode(raw, 2048)
        require(set(previous) == private_endpoint.CONFIG and previous["enabled"] is False
                and previous["protocol"] == protocol, "unretired_pair")

    disabled(config_name, "MAC-R08-001")
    if names == retained:
        return (key,)
    disabled(model_config, "MAC-K21-002")
    store.check_path(folder / "stop", owner, directory=False)
    require(private_endpoint._read(folder / "stop")[1] == b"stop\n", "unretired_pair")
    return key, model_key


def retired_model(folder, owner):
    """Require an independently retired prior deployment. Never move, reset or edit its records."""
    require(folder.resolve(strict=True) == folder and not folder.is_relative_to(fixture.ROOT), "service_directory")
    store.check_path(folder, owner, directory=True)
    config_name, secret, _, _, key = store.MODEL_FILES
    require(not any(os.path.lexists(folder / name) for name in (secret, secret + ".pending")),
            "prior_identity_present")
    store.check_path(folder / config_name, owner, directory=False)
    store.check_path(folder / key, owner, directory=False)
    config = fixture.decode(private_endpoint._read(folder / config_name)[1], 2048)
    require(set(config) == private_endpoint.CONFIG and config["enabled"] is False
            and config["protocol"] == "MAC-K21-002", "unretired_pair")
    return folder / key


def prepare(folder, owner, address, openssl, *, create, expected_request=None, model=False, previous=None,
            retired=()):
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
        require(previous is not None and folder != previous and folder.parent == previous.parent,
                "separate_model_store")
        require(len(set((folder, previous, *retired))) == 2 + len(retired)
                and all(item.parent == folder.parent for item in retired), "separate_model_store")

        def prior_keys():
            keys = [previous / name for name in retired_keys(previous, owner)]
            keys.extend(retired_model(item, owner) for item in retired)
            for item in keys:
                store.check_path(item, owner, directory=False)
            return {item: private_endpoint._read(item)[0] for item in keys}

        prior = prior_keys()
        require(names in (set(), {key, request_name}), "review_existing_store")
    else:
        require(names in (set(), {KEY, REQUEST}, {KEY, RETIRED, REQUEST}), "review_existing_store")
    require(request_name in names or create, "no_request")

    def run(*args, source=b"", output=subprocess.PIPE, cwd=folder):
        return subprocess.run([str(openssl), *args], cwd=cwd, input=source, stdout=output,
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
        emit(key, "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")
    public = run("pkey", "-in", key, "-pubout")
    if model:
        for old in prior:
            require(public != run("pkey", "-in", old.name, "-pubout", cwd=old.parent), "separate_model_key")
    if request_name not in names:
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
    if model:
        require(prior_keys() == prior, "review_retired_store")
    return dict(created=request_name not in names, key_created=not names, request_verified=True,
                requested_extensions=4, credential_issued=False, listener_started=False, certificate_installed=False)


def unused_preparation(folder, owner):
    """Only the disabled key, public request and disabled config may remain. Check supervisor separately."""
    retired_model(folder, owner)
    require({item.name for item in folder.iterdir()} == {MODEL_KEY, MODEL_REQUEST, store.MODEL_FILES[0]},
            "prior_preparation_used")
    store.check_path(folder / MODEL_REQUEST, owner, directory=False)


def request(*, create=False, expected_request=None, model=False, trial=None):
    # Offline only. No trial may enroll using an earlier gate or store.
    store.scope(model, trial)
    task = "K36" if trial == "K36-fault" else trial
    if trial in store.HUMAN_STORES:
        pilot_gates.human()
    else:
        pilot_gates.check(task or ("K21" if model else "K19"))
    folder, owner = store.directory(model=model, trial=trial)
    previous = None
    retired = []
    if trial is not None:
        # Neither load trial is a prerequisite for interactive use, or vice versa.
        # An existing alternate store must nevertheless prove retirement before switching.
        # The personal grant has its own key and requires proof that the browser test retired.
        interactive = store.HUMAN_STORES
        loads = ("K36", "K36-fault")
        others = {key: tuple(k for k in interactive if k != key and k not in store.PREVIOUS[key]) + loads
                  for key in interactive}
        others.update({key: interactive for key in loads})
        alternate = tuple(role for role in others.get(trial, ())
                          if os.path.lexists(folder.parent / store.scope(True, role)))
        for earlier in (*store.PREVIOUS[trial], *alternate):
            item, prior_owner = store.directory(model=True, trial=earlier)
            require(owner == prior_owner, "owner_changed")
            retired.append(item)
        if trial in ("RELIABILITY-ATTENDED", "RELIABILITY-SECOND", "RELIABILITY-THIRD",
                     "RELIABILITY-FOURTH", "RELIABILITY-FIFTH", "RELIABILITY-SIXTH", "RELIABILITY-SEVENTH"):
            unused_preparation(folder.parent / store.scope(True, "RELIABILITY"), owner)
    if model:
        previous, previous_owner = store.directory()
        require(owner == previous_owner, "owner_changed")
    choices = store.candidates()
    require(len(choices) == 1, "review_private_interface")
    openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
    require(openssl.is_file() and openssl.resolve() == openssl
            and not any(os.environ.get(k) for k in ("OPENSSL_CONF", "OPENSSL_MODULES", "OPENSSL_ENGINES")),
            "openssl_required")
    result = prepare(folder, owner, choices[0], openssl, create=create, expected_request=expected_request,
                     model=model, previous=previous, retired=tuple(retired))
    store.network(choices[0])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true", help="Prepare the MAC-R08-004 request without replacing files")
    action.add_argument("--check", action="store_true", help="Read and verify the pending key and CSR")
    parser.add_argument("--model", action="store_true", help="Use only a separate, gated model identity")
    parser.add_argument("--trial", choices=tuple(store.TRIALS), help="Require the selected trial's store and gates")
    try:
        args = parser.parse_args()
        print(json.dumps(request(create=args.prepare, model=args.model, trial=args.trial), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit("Enrollment held. Preserve the private files and check store, address and request.")
