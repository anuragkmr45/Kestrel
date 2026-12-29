"""Verify a separate private copy, inject receiver faults, then run the sandboxed rebuild."""
import argparse
import shutil
import tempfile
from pathlib import Path

from checks.kit_rebuild import rebuild
from checks.kit_verify import ROOT, verify


def receive(source: Path, pin: str):
    verify(source, pin)
    with tempfile.TemporaryDirectory(prefix="receiver-", dir=ROOT / ".private") as tmp:
        copy = Path(tmp) / "kit"
        shutil.copytree(source, copy, symlinks=True)
        manifest = verify(copy, pin)
        sample = next(a["path"] for a in manifest["artifacts"] if a["path"].startswith("wheels/"))
        wheel = copy / sample
        if wheel.samefile(source / sample):
            raise RuntimeError("receiver is not independent")

        def reject(expected, test_pin):
            try:
                verify(copy, test_pin)
            except ValueError as err:
                if not str(err).startswith(expected):
                    raise
                print("PASS rejected", expected, flush=True)
                return
            raise RuntimeError("receiver accepted invalid kit")

        reject("untrusted manifest", pin[:-1] + ("0" if pin[-1] != "0" else "1"))
        with wheel.open("r+b") as handle:
            first = handle.read(1)[0]
            handle.seek(0)
            handle.write(bytes([first ^ 1]))
        reject("modified artifact", pin)
        wheel.unlink()
        reject("missing or linked artifact", pin)
        shutil.copyfile(source / sample, wheel)
        verify(copy, pin)
        rebuild(copy, pin)
        verify(source, pin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("pin")
    args = parser.parse_args()
    receive(args.source.absolute(), args.pin)
