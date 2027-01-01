"""Compare only reviewed MAC-R08-001 aggregate observations, offline.

One JSON object per host on stdin, Mac first. The values are deliberately not
sufficient for release, credential retirement, K19 or endpoint admission.
"""

import sys
from typing import BinaryIO

from src.kestrel.http.contract import decode

LIMIT = 256


def compare(source: BinaryIO) -> bool:
    """Require the exact wire types, counts and fields. Never echo input."""
    expected = (
        dict(result="passed", transports=5, fixtures=4),
        dict(successes=5, dispatches=4, distinct_fixtures=4, same_correlation=True, smoke_complete=True),
    )
    for shape in expected:
        try:
            record = decode(source.readline(LIMIT + 1), cap=LIMIT)
        except ValueError:
            return False
        if type(record) is not dict or record.keys() != shape.keys():
            return False
        if any(type(record[k]) is not type(v) or record[k] != v for k, v in shape.items()):
            return False
    return not source.read(1)


def main(source: BinaryIO) -> int:
    if compare(source):
        print("MATCH R08 synthetic counters only. Review identity, termination and cleanup separately.")
        return 0
    print("HOLD R08 incomplete or inconsistent evidence. Reconcile without repeating the operation.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.stdin.buffer))
