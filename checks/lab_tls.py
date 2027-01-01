"""Ephemeral private TLS for local synthetic acceptance only."""

import subprocess


def issue(directory):
    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=directory, check=True, capture_output=True, timeout=10)

    params = ["-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-noenc"]
    for name in ("issuer", "other"):
        openssl(
            "req",
            *params,
            "-x509",
            "-days",
            "1",
            "-subj",
            "/CN=" + name,
            "-keyout",
            name + ".key",
            "-out",
            name + ".crt",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
        )
    for serial, (name, authority, purpose) in enumerate(
        (
            ("peer", "issuer", "serverAuth"),
            ("worker", "issuer", "clientAuth"),
            ("different", "issuer", "clientAuth"),
            ("outsider", "other", "clientAuth"),
        ),
        start=1,
    ):
        openssl("req", *params, "-keyout", name + ".key", "-subj", "/CN=" + name, "-out", name + ".csr")
        (directory / (name + ".key")).chmod(0o600)
        (directory / "extensions").write_text(
            f"basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage={purpose}\n"
            + (
                "subjectAltName=IP:127.0.0.1\n"
                if purpose == "serverAuth"
                else f"subjectAltName=DNS:{name}.test\n"
            )
        )
        openssl(
            "x509",
            "-req",
            "-in",
            name + ".csr",
            "-CA",
            authority + ".crt",
            "-CAkey",
            authority + ".key",
            "-set_serial",
            str(serial),
            "-days",
            "1",
            "-out",
            name + ".crt",
            "-extfile",
            "extensions",
        )
